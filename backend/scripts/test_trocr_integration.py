"""Quick smoke: load TrOCR and read one synthetic crop."""

from __future__ import annotations

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw, ImageFont

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.config import settings  # noqa: E402
from app.services import trocr_service  # noqa: E402


def main() -> int:
    # Force hybrid mode for this script only
    settings.trocr_enabled = True
    settings.handwriting_crop_engine = "hybrid"
    trocr_service.reset_for_tests()

    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "pan_crop.jpg"
        img = Image.new("RGB", (200, 80), "white")
        draw = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype("arial.ttf", 36)
        except OSError:
            font = ImageFont.load_default()
        draw.text((10, 20), "ABCDE1234F", fill="black", font=font)
        img.save(path, format="JPEG", quality=95)

        text = trocr_service.read_crop(path, "pan")
        if not text:
            err = trocr_service.load_error() or "no text"
            print("FAIL:", err)
            return 1
        print("TrOCR read:", repr(text))
        if "ABCDE1234F" in text.replace(" ", "").upper():
            print("OK — TrOCR integration ready")
            return 0
        print("WARN — text differs from synthetic label; model loaded successfully")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())