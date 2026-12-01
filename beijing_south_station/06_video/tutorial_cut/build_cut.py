"""Cuts the recorded tutorial to the reorganized script (script.txt) and puts the synthesized voice on it.

    python build_cut.py narration     script.txt -> narration.json (one entry per sentence, for the chinese-voice skill)
    (synthesize voice/s001.mp3 ... at original speed)
    python build_cut.py cut           pieces/ -> the cut video with the new voice, subtitles, and cut_timeline.txt

Picture: for every sentence the recorded range of that sentence, played faster or slower so that it lasts as long as
the new voice. The recorded picture between two sentences (drawing without talking, or talk that was dropped) is
played fast. The recorded voice is not used.
"""
import json
import pathlib
import re
import subprocess
import sys
import wave

import numpy

FOLDER = pathlib.Path(__file__).resolve().parent
RECORDED_VIDEO_FILE = pathlib.Path(r"C:\Users\qli\Videos\2026-11-29 00-06-28.mp4")
OUTPUT_NAME = "2026-11-29 00-06-28_剪辑_李谦1配音"

FRAMES_PER_SECOND = 30
SAMPLES_PER_SECOND = 44100
VOICE_PLAYBACK_SPEED = 1.25
PAUSE_AFTER_SENTENCE_SECONDS = 0.3
VOICE_LEAD_SECONDS = 0.05
SLOWEST_PICTURE_SPEED = 0.5
# Picture between two sentences: kept as it is when short, otherwise played fast.
LONGEST_GAP_KEPT_AS_RECORDED_SECONDS = 1.2
GAP_USUAL_PICTURE_SPEED = 10.0
SHORTEST_FAST_GAP_SECONDS = 0.8
LONGEST_FAST_GAP_SECONDS = 8.0
SUBTITLE_LINE_CHARACTER_COUNT = 20
TARGET_LOUDNESS_LUFS = -16


def read_script():
    entries = []
    for line in (FOLDER / "script.txt").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        start_text, end_text, text = [part.strip() for part in line.split("|", 2)]
        entries.append({
            "name": f"s{len(entries) + 1:03d}", "text": text,
            "recorded_start_seconds": float(start_text), "recorded_end_seconds": float(end_text),
        })
    for previous_entry, entry in zip(entries[:-1], entries[1:]):
        assert entry["recorded_start_seconds"] >= previous_entry["recorded_end_seconds"] - 0.01, entry
        assert entry["recorded_end_seconds"] > entry["recorded_start_seconds"], entry
    return entries


def decode_voice(voice_file):
    """The sentence as mono samples (float, -1..1) at the narration speed, pitch unchanged."""
    command = [
        "ffmpeg", "-v", "error", "-i", str(voice_file), "-filter:a", f"atempo={VOICE_PLAYBACK_SPEED}",
        "-f", "s16le", "-ac", "1", "-ar", str(SAMPLES_PER_SECOND), "-",
    ]
    raw_bytes = subprocess.run(command, capture_output=True, check=True).stdout
    return numpy.frombuffer(raw_bytes, dtype="<i2").astype("float32") / 32768.0


def plan_pieces(entries):
    """The cut as a list of pieces of the recording, each with its recorded range and its frame count in the cut."""
    pieces = []
    for entry_index, entry in enumerate(entries):
        samples = decode_voice(FOLDER / "voice" / (entry["name"] + ".mp3"))
        shown_seconds = len(samples) / SAMPLES_PER_SECOND + VOICE_LEAD_SECONDS + PAUSE_AFTER_SENTENCE_SECONDS
        is_last_entry = entry_index == len(entries) - 1
        next_recorded_start_seconds = entry["recorded_end_seconds"] if is_last_entry else entries[entry_index + 1]["recorded_start_seconds"]
        recorded_start_seconds = entry["recorded_start_seconds"]
        # A sentence that now takes longer than it did in the recording borrows picture from the pause after it.
        recorded_end_seconds = max(
            entry["recorded_end_seconds"], min(next_recorded_start_seconds, recorded_start_seconds + shown_seconds)
        )
        picture_speed = max(SLOWEST_PICTURE_SPEED, (recorded_end_seconds - recorded_start_seconds) / shown_seconds)
        pieces.append({
            "kind": "sentence", "name": entry["name"], "text": entry["text"], "samples": samples,
            "recorded_start_seconds": recorded_start_seconds, "recorded_end_seconds": recorded_end_seconds,
            "picture_speed": picture_speed, "frame_count": round(shown_seconds * FRAMES_PER_SECOND),
        })
        gap_seconds = next_recorded_start_seconds - recorded_end_seconds
        if gap_seconds < 1.5 / FRAMES_PER_SECOND:
            continue
        if gap_seconds <= LONGEST_GAP_KEPT_AS_RECORDED_SECONDS:
            gap_shown_seconds = gap_seconds
        else:
            gap_shown_seconds = min(LONGEST_FAST_GAP_SECONDS, max(SHORTEST_FAST_GAP_SECONDS, gap_seconds / GAP_USUAL_PICTURE_SPEED))
        pieces.append({
            "kind": "gap", "recorded_start_seconds": recorded_end_seconds, "recorded_end_seconds": next_recorded_start_seconds,
            "picture_speed": gap_seconds / gap_shown_seconds, "frame_count": max(1, round(gap_shown_seconds * FRAMES_PER_SECOND)),
        })
    first_frame = 0
    for piece in pieces:
        piece["start_seconds"] = first_frame / FRAMES_PER_SECOND
        first_frame += piece["frame_count"]
        piece["end_seconds"] = first_frame / FRAMES_PER_SECOND
    return pieces


def video_encoder_arguments():
    probe = subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=size=1920x1080:rate=30", "-frames:v", "5", "-c:v", "h264_nvenc", "-f", "null", "-"],
        capture_output=True,
    )
    if probe.returncode == 0:
        return ["-c:v", "h264_nvenc", "-preset", "p6", "-rc", "vbr", "-cq", "21", "-b:v", "0", "-g", "60"]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-g", "60"]


def cut_pieces(pieces):
    pieces_folder = FOLDER / "pieces"
    pieces_folder.mkdir(exist_ok=True)
    encoder_arguments = video_encoder_arguments()
    print("encoder:", encoder_arguments[1], flush=True)
    piece_files = []
    for piece_index, piece in enumerate(pieces):
        recorded_seconds = piece["recorded_end_seconds"] - piece["recorded_start_seconds"]
        key_text = f"{piece['recorded_start_seconds']:.3f}_{recorded_seconds:.3f}_{piece['picture_speed']:.4f}_{piece['frame_count']}"
        piece_file = pieces_folder / f"piece_{piece_index:04d}.mp4"
        key_file = pieces_folder / f"piece_{piece_index:04d}.txt"
        piece_files.append(piece_file)
        if piece_file.exists() and key_file.exists() and key_file.read_text() == key_text:
            continue
        picture_filter = (
            f"setpts=(PTS-STARTPTS)/{piece['picture_speed']:.5f},fps={FRAMES_PER_SECOND},"
            "tpad=stop_mode=clone:stop_duration=30,format=yuv420p"
        )
        subprocess.run([
            "ffmpeg", "-v", "error", "-y", "-ss", f"{piece['recorded_start_seconds']:.3f}", "-t", f"{recorded_seconds + 0.2:.3f}",
            "-i", str(RECORDED_VIDEO_FILE), "-an", "-vf", picture_filter, "-frames:v", str(piece["frame_count"]),
            *encoder_arguments, "-video_track_timescale", "30000", str(piece_file),
        ], check=True)
        key_file.write_text(key_text)
        if piece_index % 25 == 0:
            print(f"piece {piece_index} of {len(pieces)}", flush=True)
    return piece_files


def write_voice_track(pieces, track_file):
    total_seconds = pieces[-1]["end_seconds"]
    track = numpy.zeros(int(round(total_seconds * SAMPLES_PER_SECOND)) + SAMPLES_PER_SECOND, dtype="float32")
    for piece in pieces:
        if piece["kind"] != "sentence":
            continue
        first_sample = int(round((piece["start_seconds"] + VOICE_LEAD_SECONDS) * SAMPLES_PER_SECOND))
        track[first_sample:first_sample + len(piece["samples"])] += piece["samples"]
    with wave.open(str(track_file), "wb") as wave_file:
        wave_file.setnchannels(1)
        wave_file.setsampwidth(2)
        wave_file.setframerate(SAMPLES_PER_SECOND)
        wave_file.writeframes((numpy.clip(track, -1.0, 1.0) * 32767).astype("<i2").tobytes())


def subtitle_stamp(seconds):
    milliseconds = int(round(seconds * 1000))
    return f"{milliseconds // 3600000:02d}:{milliseconds // 60000 % 60:02d}:{milliseconds // 1000 % 60:02d},{milliseconds % 1000:03d}"


def clock_text(seconds):
    return f"{int(seconds // 60):02d}:{seconds % 60:04.1f}"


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


def write_subtitles(pieces, subtitle_file):
    blocks = []
    for piece in pieces:
        if piece["kind"] != "sentence":
            continue
        lines = subtitle_lines(piece["text"])
        total_character_count = sum(len(line) for line in lines)
        spoken_seconds = len(piece["samples"]) / SAMPLES_PER_SECOND
        line_start_seconds = piece["start_seconds"] + VOICE_LEAD_SECONDS
        for line in lines:
            line_end_seconds = line_start_seconds + spoken_seconds * len(line) / total_character_count
            blocks.append(f"{len(blocks) + 1}\n{subtitle_stamp(line_start_seconds)} --> {subtitle_stamp(line_end_seconds)}\n{line}\n")
            line_start_seconds = line_end_seconds
    subtitle_file.write_text("\n".join(blocks), encoding="utf-8")


def write_timeline(pieces, timeline_file):
    lines = ["time in the cut | time in the recording | picture speed | sentence"]
    for piece in pieces:
        text = piece["text"] if piece["kind"] == "sentence" else "(no talk: picture played fast)" if piece["picture_speed"] > 1.01 else "(pause)"
        lines.append(
            f"{clock_text(piece['start_seconds'])}-{clock_text(piece['end_seconds'])} | "
            f"{clock_text(piece['recorded_start_seconds'])}-{clock_text(piece['recorded_end_seconds'])} | "
            f"x{piece['picture_speed']:.2f} | {text}"
        )
    timeline_file.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    step = sys.argv[1]
    entries = read_script()
    if step == "narration":
        narration = [{"name": entry["name"], "text": entry["text"]} for entry in entries]
        (FOLDER / "narration.json").write_text(json.dumps(narration, ensure_ascii=False, indent=1), encoding="utf-8")
        print(len(narration), "sentences,", sum(len(entry["text"]) for entry in narration), "characters")
        return
    pieces = plan_pieces(entries)
    write_timeline(pieces, FOLDER / "cut_timeline.txt")
    sentence_pieces = [piece for piece in pieces if piece["kind"] == "sentence"]
    print(f"{len(pieces)} pieces, cut length {clock_text(pieces[-1]['end_seconds'])}", flush=True)
    print("sentence picture speed: slowest x%.2f, fastest x%.2f" % (
        min(piece["picture_speed"] for piece in sentence_pieces), max(piece["picture_speed"] for piece in sentence_pieces)))
    if step == "plan":
        return
    piece_files = cut_pieces(pieces)
    list_file = FOLDER / "pieces" / "list.txt"
    list_file.write_text("".join(f"file '{piece_file.name}'\n" for piece_file in piece_files), encoding="utf-8")
    track_file = FOLDER / "voice_track.wav"
    write_voice_track(pieces, track_file)
    output_video_file = FOLDER / (OUTPUT_NAME + ".mp4")
    loudness_filter = f"loudnorm=I={TARGET_LOUDNESS_LUFS}:TP=-1.5:LRA=11,aresample={SAMPLES_PER_SECOND}"
    subprocess.run([
        "ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(list_file), "-i", str(track_file),
        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-filter:a", loudness_filter, "-ac", "2",
        "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(output_video_file),
    ], check=True)
    write_subtitles(pieces, FOLDER / (OUTPUT_NAME + ".srt"))
    print(output_video_file)


if __name__ == "__main__":
    main()
