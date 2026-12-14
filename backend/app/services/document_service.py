import shutil
import tempfile
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import settings
from app.services.pdf_service import render_pdf_pages
from app.utils.file_utils import UploadError, detect_image_format, looks_like_pdf, sanitize_filename


def prepare_image(data: bytes, original_name: str | None) -> tuple[Path, Path]:
    """Write one validated image and a resized JPEG. Returns (temp_dir, jpeg_path)."""
    if looks_like_pdf(data):
        raise UploadError(
            "This endpoint accepts one JPEG, PNG, or WebP image. PDF upload is not enabled yet.",
            status_code=400,
        )
    temp_dir, pages = prepare_pages(data, original_name)
    return temp_dir, pages[0]["path"]


def prepare_pages(data: bytes, original_name: str | None) -> tuple[Path, list[dict]]:
    """Write a supported document as one JPEG per page."""
    assert_supported_document(data)
    settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    temp_dir = Path(tempfile.mkdtemp(prefix="doc-", dir=settings.uploads_dir))
    try:
        if looks_like_pdf(data):
            rendered = render_pdf_pages(data, temp_dir)
            pages = []
            for index, image_path in enumerate(rendered, start=1):
                prepared = temp_dir / f"prepared-{index}.jpg"
                resize_to_jpeg(image_path, prepared)
                pages.append({"page": index, "path": prepared})
            return temp_dir, pages

        image_format = detect_image_format(data)
        safe_name = sanitize_filename(original_name)
        suffix = {"jpeg": ".jpg", "png": ".png", "webp": ".webp"}[image_format]
        if not safe_name.lower().endswith(suffix):
            safe_name = f"{Path(safe_name).stem}{suffix}"
        original_path = temp_dir / safe_name
        prepared_path = temp_dir / "prepared.jpg"
        original_path.write_bytes(data)
        resize_to_jpeg(original_path, prepared_path)
        return temp_dir, [{"page": 1, "path": prepared_path}]
    except UploadError:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise
    except Exception:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise


def prepare_form_pages(
    data: bytes,
    original_name: str | None,
    page_numbers: list[int] | None = None,
    *,
    dest_dir: Path | None = None,
) -> tuple[Path, list[dict]]:
    """Render onboarding-form pages at form DPI / max side. Attachments stay on prepare_pages.

    page_numbers is 1-based. When None, every PDF page is rendered at form quality
    (standalone form extract). Packet flow passes only the form page subset.
    """
    del original_name  # kept for call-site symmetry with prepare_pages
    assert_supported_document(data)
    if not looks_like_pdf(data):
        raise UploadError("Form page prep expects a PDF.", status_code=400)
    owns_dir = dest_dir is None
    if owns_dir:
        settings.uploads_dir.mkdir(parents=True, exist_ok=True)
        dest_dir = Path(tempfile.mkdtemp(prefix="form-", dir=settings.uploads_dir))
    try:
        rendered = render_pdf_pages(
            data,
            dest_dir,
            dpi=settings.form_pdf_dpi,
            page_numbers=page_numbers,
        )
        pages = []
        for image_path in rendered:
            # page-N.png → N
            stem = image_path.stem
            page_number = int(stem.split("-")[-1])
            prepared = dest_dir / f"form-prepared-{page_number}.jpg"
            resize_to_jpeg(image_path, prepared, max_side=settings.form_max_image_side)
            # Keep pre-thumbnail PNG for high-res field crops (handwriting path).
            pages.append({"page": page_number, "path": prepared, "source_path": image_path})
        return dest_dir, pages
    except Exception:
        if owns_dir and dest_dir is not None:
            shutil.rmtree(dest_dir, ignore_errors=True)
        raise


def assert_supported_document(data: bytes) -> None:
    if looks_like_pdf(data) or detect_image_format(data):
        return
    raise UploadError(
        "Upload must be a JPEG, PNG, WebP, or PDF.",
        status_code=400,
    )


def resize_to_jpeg(src: Path, dest: Path, *, max_side: int | None = None) -> None:
    try:
        with Image.open(src) as image:
            image = ImageOps.exif_transpose(image)
            image = image.convert("RGB")
            if image.width < 1 or image.height < 1:
                raise UploadError("Image has no visible content.", status_code=400)
            side = int(max_side) if max_side is not None else settings.max_image_side
            image.thumbnail(
                (side, side),
                Image.Resampling.LANCZOS,
            )
            image.save(dest, format="JPEG", quality=85)
    except UploadError:
        raise
    except (UnidentifiedImageError, OSError) as exc:
        raise UploadError("The image could not be read.", status_code=400) from exc


def crop_name_region(src: Path, dest: Path) -> None:
    """Crop the upper personal-details band so a name pass does not re-read the whole form."""
    with Image.open(src) as image:
        image = ImageOps.exif_transpose(image).convert("RGB")
        width, height = image.size
        top = int(height * 0.12)
        bottom = int(height * 0.58)
        if bottom - top < 80:
            top, bottom = 0, height
        image.crop((0, top, width, bottom)).save(dest, format="JPEG", quality=90)


def crop_aadhaar_number_region(src: Path, dest: Path) -> None:
    """Crop the detail column where the 12-digit Aadhaar is printed (avoid photo + VID band)."""
    with Image.open(src) as image:
        image = ImageOps.exif_transpose(image).convert("RGB")
        width, height = image.size
        left = int(width * 0.32)
        top = int(height * 0.50)
        bottom = int(height * 0.86)
        if bottom - top < 80:
            top = int(height * 0.42)
            bottom = int(height * 0.92)
        image.crop((left, top, width, bottom)).save(dest, format="JPEG", quality=90)


def crop_identity_details_region(src: Path, dest: Path) -> None:
    """Upper/middle band for holder name and DOB on ID cards."""
    crop_name_region(src, dest)


def crop_document_number_region(src: Path, dest: Path) -> None:
    """Middle band for passport / driving-licence numbers."""
    crop_pan_number_region(src, dest)


def crop_pan_number_region(src: Path, dest: Path) -> None:
    """Crop the middle band where PAN is typically printed below the holder name."""
    with Image.open(src) as image:
        image = ImageOps.exif_transpose(image).convert("RGB")
        width, height = image.size
        top = int(height * 0.38)
        bottom = int(height * 0.78)
        if bottom - top < 80:
            top, bottom = int(height * 0.25), int(height * 0.85)
        image.crop((0, top, width, bottom)).save(dest, format="JPEG", quality=90)


def crop_norm_bbox(
    src: Path,
    dest: Path,
    bbox_norm: list[float],
    *,
    pad: float = 0.012,
    expand_y: float = 0.0,
    enhance: bool = False,
    upscale: float = 1.0,
    min_long_side: int = 0,
) -> None:
    """Crop using normalized [x0, y0, x1, y1] coordinates in 0–1 page space."""
    if len(bbox_norm) != 4:
        raise ValueError("bbox_norm must have four values")
    x0, y0, x1, y1 = (float(v) for v in bbox_norm)
    x0 = max(0.0, x0 - pad)
    y0 = max(0.0, y0 - pad)
    x1 = min(1.0, x1 + pad)
    y1 = min(1.0, y1 + pad + max(0.0, expand_y))
    with Image.open(src) as image:
        image = ImageOps.exif_transpose(image).convert("RGB")
        width, height = image.size
        left = max(0, min(width, int(width * x0)))
        top = max(0, min(height, int(height * y0)))
        right = max(left + 1, min(width, int(width * x1)))
        bottom = max(top + 1, min(height, int(height * y1)))
        cropped = image.crop((left, top, right, bottom))
        if enhance:
            cropped = ImageOps.autocontrast(cropped, cutoff=1)
        scale = max(1.0, float(upscale or 1.0))
        if min_long_side and max(cropped.size) < min_long_side:
            scale = max(scale, float(min_long_side) / float(max(cropped.size)))
        if scale > 1.01:
            new_size = (
                max(1, int(cropped.width * scale)),
                max(1, int(cropped.height * scale)),
            )
            cropped = cropped.resize(new_size, Image.Resampling.LANCZOS)
        cropped.save(dest, format="JPEG", quality=95)


def cleanup_temp(temp_dir: Path | None) -> None:
    if temp_dir is not None and temp_dir.exists():
        shutil.rmtree(temp_dir, ignore_errors=True)
