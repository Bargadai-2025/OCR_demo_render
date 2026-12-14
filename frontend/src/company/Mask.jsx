/** Opaque cover so SVG mock chrome under live overlays cannot show through. */
export default function Mask({ left, top, width, height, color = "#fff", radius = 0, zIndex = 3, className = "" }) {
  return (
    <div
      className={`co-ov co-mask ${className}`}
      style={{
        left,
        top,
        width,
        height,
        background: color,
        borderRadius: radius,
        zIndex,
      }}
      aria-hidden="true"
    />
  )
}
