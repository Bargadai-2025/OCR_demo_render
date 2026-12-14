import logging

import pymupdf

from app.config import settings
from app.utils.file_utils import UploadError

logger = logging.getLogger(__name__)


def render_pdf_pages(
    data: bytes,
    dest_dir,
    *,
    dpi: int | None = None,
    page_numbers: list[int] | None = None,
) -> list:
    """Render PDF pages to PNG. page_numbers are 1-based when provided."""
    try:
        document = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise UploadError("The PDF could not be read.", status_code=400) from exc

    try:
        if document.needs_pass:
            raise UploadError("Password-protected PDFs are not supported.", status_code=400)
        page_count = document.page_count
        if page_count < 1:
            raise UploadError("The PDF has no pages.", status_code=400)
        if page_count > settings.max_pdf_pages:
            raise UploadError(
                f"The PDF has {page_count} pages. The limit is {settings.max_pdf_pages}.",
                status_code=400,
            )

        use_dpi = int(dpi) if dpi is not None else settings.pdf_dpi
        zoom = use_dpi / 72
        matrix = pymupdf.Matrix(zoom, zoom)
        if page_numbers is None:
            indices = list(range(page_count))
        else:
            indices = []
            for number in page_numbers:
                if not isinstance(number, int) or number < 1 or number > page_count:
                    continue
                indices.append(number - 1)
        paths = []
        for index in indices:
            pixmap = document.load_page(index).get_pixmap(matrix=matrix, alpha=False)
            path = dest_dir / f"page-{index + 1}.png"
            pixmap.save(path)
            paths.append(path)
        logger.info("pdf rendered pages=%s dpi=%s", len(paths), use_dpi)
        return paths
    finally:
        document.close()
