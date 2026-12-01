"""Cover of the tutorial: the current station on the left, the planned station on the right, the title in 新青年体."""
import pathlib

from PIL import Image, ImageDraw, ImageFilter, ImageFont

FOLDER = pathlib.Path(__file__).resolve().parent
FONT_FILE = FOLDER / "cover_title_font.ttf"
PAGE_WIDTH_PIXELS = 1242
PAGE_HEIGHT_PIXELS = 1656
DIVIDER_WIDTH_PIXELS = 6
# (text, letter height as font size); the same three lines as on the cover of the first episode.
TITLE_LINES = [("北京南站", 240), ("城市设计(2)", 215), ("better北京系列", 150)]
TITLE_TOP_PIXELS = 60
LINE_GAP_PIXELS = 30
SIDE_MARGIN_PIXELS = 70
SHADOW_OFFSET_PIXELS = 8
SHADOW_BLUR_RADIUS_PIXELS = 12

half_width = PAGE_WIDTH_PIXELS // 2
cover = Image.new("RGB", (PAGE_WIDTH_PIXELS, PAGE_HEIGHT_PIXELS), "white")
for half_index, file_name in enumerate(["cover_half_existing.png", "cover_half_planned.png"]):
    half = Image.open(FOLDER / file_name).convert("RGB").resize((half_width, PAGE_HEIGHT_PIXELS), Image.LANCZOS)
    cover.paste(half, (half_index * half_width, 0))
cover.paste("white", (half_width - DIVIDER_WIDTH_PIXELS // 2, 0, half_width + DIVIDER_WIDTH_PIXELS // 2, PAGE_HEIGHT_PIXELS))
cover.save(FOLDER / "cover_without_text.jpg", quality=93)

shadow_layer = Image.new("RGBA", cover.size, (0, 0, 0, 0))
text_layer = Image.new("RGBA", cover.size, (0, 0, 0, 0))
line_top = TITLE_TOP_PIXELS
for line_text, size_pixels in TITLE_LINES:
    font = ImageFont.truetype(str(FONT_FILE), size_pixels)
    left, top, right, bottom = font.getbbox(line_text)
    if right - left > PAGE_WIDTH_PIXELS - 2 * SIDE_MARGIN_PIXELS:
        font = ImageFont.truetype(str(FONT_FILE), int(size_pixels * (PAGE_WIDTH_PIXELS - 2 * SIDE_MARGIN_PIXELS) / (right - left)))
        left, top, right, bottom = font.getbbox(line_text)
    position = ((PAGE_WIDTH_PIXELS - (right - left)) / 2 - left, line_top - top)
    ImageDraw.Draw(shadow_layer).text(
        (position[0] + SHADOW_OFFSET_PIXELS, position[1] + SHADOW_OFFSET_PIXELS), line_text, font=font, fill=(25, 30, 40, 215)
    )
    ImageDraw.Draw(text_layer).text(position, line_text, font=font, fill=(255, 255, 255, 255))
    line_top += (bottom - top) + LINE_GAP_PIXELS
shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(SHADOW_BLUR_RADIUS_PIXELS))
titled_cover = Image.alpha_composite(Image.alpha_composite(cover.convert("RGBA"), shadow_layer), text_layer).convert("RGB")
titled_cover.save(FOLDER / "cover.jpg", quality=93)
