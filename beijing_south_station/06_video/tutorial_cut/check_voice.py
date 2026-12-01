"""Transcribes every synthesized sentence with Whisper and lists the ones that differ clearly from the script."""
import json
import pathlib
import re

import whisper
import difflib

FOLDER = pathlib.Path(__file__).resolve().parent
DIGITS = {"0": "零", "1": "一", "2": "二", "3": "三", "4": "四", "5": "五", "6": "六", "7": "七", "8": "八", "9": "九"}


def sounds(text):
    text = "".join(DIGITS.get(character, character) for character in text)
    return re.sub(r"[^一-鿿A-Za-z]", "", text)


model = whisper.load_model("medium", device="cuda")
narration = json.loads((FOLDER / "narration.json").read_text(encoding="utf-8"))
report_lines = []
for entry in narration:
    result = model.transcribe(str(FOLDER / "voice" / (entry["name"] + ".mp3")), language="zh", initial_prompt="以下是普通话的句子。", verbose=False)
    heard_text = "".join(segment["text"] for segment in result["segments"])
    if difflib.SequenceMatcher(None, sounds(heard_text), sounds(entry["text"])).ratio() < 0.9:
        report_lines.append(f"{entry['name']}\n  script: {entry['text']}\n  heard:  {heard_text}")
(FOLDER / "voice_check.txt").write_text("\n".join(report_lines) + "\n", encoding="utf-8")
print(len(report_lines), "of", len(narration), "sentences differ")
