"""Puts the synthesized sentences (voice/s001.mp3 ...) on the timeline of the recorded video and writes a copy of the
video with the new voice. The picture is copied without re-encoding; the recorded voice is dropped.

Every sentence starts where it started in the recording. It is played at the usual narration speed; a sentence that
would run into the next one is played faster, up to a limit, and only then is the next sentence pushed back.

    python build_narration.py        sentences and their start times -> narration.json
    (synthesize voice/ with the chinese-voice skill, original speed)
    python replace_voice.py
"""
import json
import pathlib
import re
import subprocess
import wave

import numpy

FOLDER = pathlib.Path(__file__).resolve().parent
RECORDING_FOLDER = FOLDER.parent / "11月26日北京南站"
RECORDED_VIDEO_FILE = RECORDING_FOLDER / "11月26日北京南站.mp4"
OUTPUT_NAME = "11月26日北京南站_李谦1配音"

SAMPLES_PER_SECOND = 44100
USUAL_PLAYBACK_SPEED = 1.25
FASTEST_PLAYBACK_SPEED = 1.5
PAUSE_BETWEEN_SENTENCES_SECONDS = 0.12
SUBTITLE_LINE_CHARACTER_COUNT = 20
TARGET_LOUDNESS_LUFS = -16


def decode_voice(voice_file, playback_speed):
    """The sentence as mono samples (float, -1..1) at the given speed, pitch unchanged."""
    command = [
        "ffmpeg", "-v", "error", "-i", str(voice_file), "-filter:a", f"atempo={playback_speed:.5f}",
        "-f", "s16le", "-ac", "1", "-ar", str(SAMPLES_PER_SECOND), "-",
    ]
    raw_bytes = subprocess.run(command, capture_output=True, check=True).stdout
    return numpy.frombuffer(raw_bytes, dtype="<i2").astype("float32") / 32768.0


def video_duration_seconds():
    command = ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(RECORDED_VIDEO_FILE)]
    return float(subprocess.run(command, capture_output=True, check=True, text=True).stdout.strip())


def place_sentences(narration, total_duration_seconds):
    """Decides start time and playback speed of every sentence; returns the placed sentences with their samples."""
    placed_sentences = []
    previous_end_seconds = 0.0
    for sentence_index, sentence in enumerate(narration):
        voice_file = FOLDER / "voice" / (sentence["name"] + ".mp3")
        original_speed_duration_seconds = len(decode_voice(voice_file, 1.0)) / SAMPLES_PER_SECOND
        start_seconds = max(sentence["start_seconds"], previous_end_seconds + PAUSE_BETWEEN_SENTENCES_SECONDS)
        is_last_sentence = sentence_index == len(narration) - 1
        next_start_seconds = total_duration_seconds if is_last_sentence else narration[sentence_index + 1]["start_seconds"]
        available_seconds = max(0.5, next_start_seconds - PAUSE_BETWEEN_SENTENCES_SECONDS - start_seconds)
        playback_speed = min(FASTEST_PLAYBACK_SPEED, max(USUAL_PLAYBACK_SPEED, original_speed_duration_seconds / available_seconds))
        samples = decode_voice(voice_file, playback_speed)
        end_seconds = start_seconds + len(samples) / SAMPLES_PER_SECOND
        placed_sentences.append({
            "name": sentence["name"], "text": sentence["text"], "samples": samples,
            "start_seconds": start_seconds, "end_seconds": end_seconds, "playback_speed": playback_speed,
            "delay_seconds": start_seconds - sentence["start_seconds"],
            "overrun_seconds": max(0.0, end_seconds - next_start_seconds),
        })
        previous_end_seconds = end_seconds
    return placed_sentences


def write_voice_track(placed_sentences, total_duration_seconds, track_file):
    track = numpy.zeros(int(round(total_duration_seconds * SAMPLES_PER_SECOND)), dtype="float32")
    for sentence in placed_sentences:
        first_sample = int(round(sentence["start_seconds"] * SAMPLES_PER_SECOND))
        samples = sentence["samples"][: max(0, len(track) - first_sample)]
        track[first_sample:first_sample + len(samples)] += samples
    with wave.open(str(track_file), "wb") as wave_file:
        wave_file.setnchannels(1)
        wave_file.setsampwidth(2)
        wave_file.setframerate(SAMPLES_PER_SECOND)
        wave_file.writeframes((numpy.clip(track, -1.0, 1.0) * 32767).astype("<i2").tobytes())


def subtitle_stamp(seconds):
    milliseconds = int(round(seconds * 1000))
    return f"{milliseconds // 3600000:02d}:{milliseconds // 60000 % 60:02d}:{milliseconds // 1000 % 60:02d},{milliseconds % 1000:03d}"


def subtitle_lines(text):
    """Cuts a sentence at its punctuation into lines short enough for one subtitle; the punctuation is not shown."""
    phrases = [phrase.strip() for phrase in re.split(r"[，。？：；、！“”]+", text) if phrase.strip()]
    lines = []
    for phrase in phrases:
        if lines and len(lines[-1]) + len(phrase) + 1 <= SUBTITLE_LINE_CHARACTER_COUNT:
            lines[-1] += " " + phrase
        else:
            lines.append(phrase)
    return lines


def write_subtitles(placed_sentences, subtitle_file):
    blocks = []
    for sentence in placed_sentences:
        lines = subtitle_lines(sentence["text"])
        total_character_count = sum(len(line) for line in lines)
        spoken_seconds = sentence["end_seconds"] - sentence["start_seconds"]
        line_start_seconds = sentence["start_seconds"]
        for line in lines:
            line_end_seconds = line_start_seconds + spoken_seconds * len(line) / total_character_count
            blocks.append(f"{len(blocks) + 1}\n{subtitle_stamp(line_start_seconds)} --> {subtitle_stamp(line_end_seconds)}\n{line}\n")
            line_start_seconds = line_end_seconds
    subtitle_file.write_text("\n".join(blocks), encoding="utf-8")
    return len(blocks)


def main():
    narration = json.loads((FOLDER / "narration.json").read_text(encoding="utf-8"))
    total_duration_seconds = video_duration_seconds()
    placed_sentences = place_sentences(narration, total_duration_seconds)

    track_file = FOLDER / "voice_track.wav"
    write_voice_track(placed_sentences, total_duration_seconds, track_file)
    output_video_file = RECORDING_FOLDER / (OUTPUT_NAME + ".mp4")
    loudness_filter = f"loudnorm=I={TARGET_LOUDNESS_LUFS}:TP=-1.5:LRA=11,aresample={SAMPLES_PER_SECOND}"
    subprocess.run([
        "ffmpeg", "-v", "error", "-y", "-i", str(RECORDED_VIDEO_FILE), "-i", str(track_file),
        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-filter:a", loudness_filter, "-ac", "2",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(output_video_file),
    ], check=True)
    subprocess.run([
        "ffmpeg", "-v", "error", "-y", "-i", str(output_video_file), "-vn", "-c:a", "libmp3lame", "-b:a", "192k",
        str(RECORDING_FOLDER / (OUTPUT_NAME + ".mp3")),
    ], check=True)
    subtitle_count = write_subtitles(placed_sentences, RECORDING_FOLDER / (OUTPUT_NAME + ".srt"))

    report_lines = ["name  start  end  speed  delay  overrun"]
    for sentence in placed_sentences:
        report_lines.append(
            f"{sentence['name']} {sentence['start_seconds']:7.2f} {sentence['end_seconds']:7.2f} "
            f"x{sentence['playback_speed']:.2f} {sentence['delay_seconds']:5.2f} {sentence['overrun_seconds']:5.2f}"
        )
    (FOLDER / "placement_report.txt").write_text("\n".join(report_lines) + "\n", encoding="utf-8")
    faster_sentences = [sentence for sentence in placed_sentences if sentence["playback_speed"] > USUAL_PLAYBACK_SPEED + 0.005]
    delayed_sentences = [sentence for sentence in placed_sentences if sentence["delay_seconds"] > 0.3]
    print(f"{len(placed_sentences)} sentences, {subtitle_count} subtitle lines")
    print(f"faster than x{USUAL_PLAYBACK_SPEED}: {len(faster_sentences)} "
          f"(fastest x{max(sentence['playback_speed'] for sentence in placed_sentences):.2f})")
    print(f"start more than 0.3 s late: {len(delayed_sentences)} "
          f"(latest {max(sentence['delay_seconds'] for sentence in placed_sentences):.2f} s)")
    print(f"last sentence ends at {placed_sentences[-1]['end_seconds']:.2f} s of {total_duration_seconds:.2f} s")
    print(output_video_file)


if __name__ == "__main__":
    main()
