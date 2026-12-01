"""Downloads the Wikimedia Commons pictures listed in reference_images.md into reference_images/ (at most 1920 px wide)."""
import pathlib
import re
import time
import urllib.parse
import urllib.request

FOLDER = pathlib.Path(__file__).resolve().parent
OUTPUT_FOLDER = FOLDER / "reference_images"
LARGEST_WIDTH_PIXELS = 1920
REQUEST_HEADERS = {"User-Agent": "reference-image-fetch/1.0 (script)"}

OUTPUT_FOLDER.mkdir(exist_ok=True)
credit_lines = ["file | description | author, licence | source"]
topic_number = 0
picture_number = 0
failed = []
for line in (FOLDER / "reference_images.md").read_text(encoding="utf-8").splitlines():
    topic_match = re.match(r"## (\d+)\.", line)
    if topic_match:
        topic_number = int(topic_match.group(1))
        picture_number = 0
        continue
    entry_match = re.match(r"- (.+?) — `(.+?)` — (.+)", line)
    if not entry_match:
        continue
    description, commons_name, credit = entry_match.groups()
    picture_number += 1
    extension = commons_name.rsplit(".", 1)[-1].lower()
    safe_name = re.sub(r"[^\w\-]+", "_", commons_name.rsplit(".", 1)[0])[:70]
    output_file = OUTPUT_FOLDER / f"{topic_number:02d}_{picture_number:02d}_{safe_name}.{extension}"
    source_page = "https://commons.wikimedia.org/wiki/File:" + commons_name
    if not output_file.exists():
        url = ("https://commons.wikimedia.org/wiki/Special:FilePath/" + urllib.parse.quote(commons_name)
               + f"?width={LARGEST_WIDTH_PIXELS}")
        try:
            request = urllib.request.Request(url, headers=REQUEST_HEADERS)
            with urllib.request.urlopen(request, timeout=90) as response:
                content = response.read()
            if not response.headers.get("Content-Type", "").startswith("image/"):
                raise ValueError("not an image: " + response.headers.get("Content-Type", ""))
            output_file.write_bytes(content)
        except Exception as download_error:
            failed.append(f"{commons_name}: {str(download_error)[:60]}")
            time.sleep(20)
            continue
        time.sleep(8)
    credit_lines.append(f"{output_file.name} | {description} | {credit} | {source_page}")
(OUTPUT_FOLDER / "credits.txt").write_text("\n".join(credit_lines) + "\n", encoding="utf-8")
print(len(credit_lines) - 1, "pictures;", len(failed), "failed")
for failure in failed:
    print("  ", failure)
