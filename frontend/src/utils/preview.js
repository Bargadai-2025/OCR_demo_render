export function isPdfName(filename) {
  return /\.pdf$/i.test(filename || "")
}

export function isImageName(filename) {
  return /\.(jpe?g|png|webp)$/i.test(filename || "")
}

/** Build modal page list from the uploaded file, including KYC pages that follow the form. */
export function buildPreviewPages({ file, localUrl, documents = [] }) {
  const pages = documents.flatMap((document) => document?.pages || [])
  if (pages.length) {
    return pages
      .slice()
      .sort((left, right) => (left.page || 0) - (right.page || 0))
      .map((page) => ({
        page: page.page,
        url: page.preview_url || localUrl,
        isPdf: !page.preview_url && isPdfName(file?.name),
        field_overlays: page.field_overlays || [],
      }))
  }
  if (!file || !localUrl) return []
  return [
    {
      page: 1,
      url: localUrl,
      isPdf: isPdfName(file.name),
    },
  ]
}

/** Page count from an uncompressed PDF. Compressed files return 1. */
export function countPdfPages(bytes) {
  const text = new TextDecoder("latin1").decode(bytes)
  const pageObjects = text.match(/\/Type\s*\/Page(?!s)/g)
  if (pageObjects?.length) return pageObjects.length
  const counts = [...text.matchAll(/\/Type\s*\/Pages[\s\S]{0,300}?\/Count\s+(\d+)/g)].map((match) => Number(match[1]))
  if (counts.length) return Math.max(...counts)
  return 1
}
