/**
 * Field boxes (normalized 0-1) over a page preview image.
 * `emphasis` marks the box for the field being shown. `accuracy` says how precise it is:
 *   exact  - the value's own area: strong outline, rest of the page dimmed
 *   region - the stored extraction region that contains the value: dashed outline
 */
export default function FieldRegionOverlay({ overlays = [], emphasis = false, accuracy = "exact" }) {
  if (!overlays.length) return null

  return (
    <>
      {overlays.map((item, index) => {
        const box = toCornerBox(item.bbox_norm || item.box || item.bbox)
        if (!box) return null
        const [x0, y0, x1, y1] = box
        const mode = emphasis ? ` co-field-hit-on co-field-hit-${accuracy}` : ""
        return (
          <div
            key={`${item.field_key || item.label || "f"}-${index}`}
            className={`co-field-hit${mode}`}
            style={{
              left: `${x0 * 100}%`,
              top: `${y0 * 100}%`,
              width: `${Math.max(x1 - x0, 0.004) * 100}%`,
              height: `${Math.max(y1 - y0, 0.004) * 100}%`,
            }}
            title={item.label || item.field_key}
          >
            <span className="co-field-hit-label">{item.label || item.field_key}</span>
          </div>
        )
      })}
    </>
  )
}

/** Accept [x0,y0,x1,y1] corners or [x,y,w,h] when w/h would make y1/x1 smaller than origin. */
function toCornerBox(bbox) {
  if (!Array.isArray(bbox) || bbox.length < 4) return null
  const [a, b, c, d] = bbox.map(Number)
  if ([a, b, c, d].some((n) => !Number.isFinite(n))) return null
  if (c < a || d < b) return [a, b, a + c, b + d]
  return [a, b, c, d]
}
