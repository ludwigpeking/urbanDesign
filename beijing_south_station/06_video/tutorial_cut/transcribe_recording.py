"""Transcribes the recorded tutorial with Whisper: segments with word start and end times, written as JSON."""
import json
import sys

import whisper

audio_path = sys.argv[1]
output_path = sys.argv[2]
language = sys.argv[3] if len(sys.argv) > 3 else None

model = whisper.load_model("medium", device="cuda")
result = model.transcribe(
    audio_path,
    language=language,
    word_timestamps=True,
    condition_on_previous_text=False,
    verbose=False,
)
segments = []
for segment in result["segments"]:
    segments.append({
        "start_seconds": round(segment["start"], 2),
        "end_seconds": round(segment["end"], 2),
        "text": segment["text"].strip(),
        "no_speech_probability": round(segment["no_speech_prob"], 3),
        "words": [
            {"word": word["word"], "start_seconds": round(word["start"], 2), "end_seconds": round(word["end"], 2)}
            for word in segment.get("words", [])
        ],
    })
with open(output_path, "w", encoding="utf-8") as output_file:
    json.dump({"language": result["language"], "segments": segments}, output_file, ensure_ascii=False, indent=1)
print("language", result["language"], "segments", len(segments))
