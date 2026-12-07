"""Images: a metadata chunk so images are findable. Gemini vision (multimodal/vision.py) adds the content."""
from pathlib import Path

from ...schemas import ChunkIn, Modality

MIN_SIDE = 64


def image_size(path: Path) -> tuple[int, int] | None:
    if path.suffix.lower() == ".svg":
        return None
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.size
    except Exception:
        return None


def svg_text(path: Path) -> str:
    """SVG <text> labels read directly (never rendered, edge case F15). Raster text comes from Gemini vision."""
    if path.suffix.lower() != ".svg":
        return ""
    import re
    raw = path.read_text(encoding="utf-8", errors="replace")
    return " ".join(re.findall(r"<text[^>]*>([^<]+)</text>", raw))[:3000]


def parse_image(path: Path, rel: str) -> list[ChunkIn]:
    size = image_size(path)
    if size and min(size) < MIN_SIDE:
        return []  # icons/badges (V3, F16)
    ocr = svg_text(path).strip()
    text = f"Image {rel}" + (f" ({size[0]}x{size[1]})" if size else "") + (f"\nOCR text: {ocr}" if ocr else "")
    return [ChunkIn(path=rel, modality=Modality.image, image_ref=rel, symbol_type="image", text=text,
                    extra={"size": size, "ocr": ocr})]
