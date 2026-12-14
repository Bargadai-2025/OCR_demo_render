/** Stage back/forward — green #24aa4d circles matching the original SVG chrome positions. */
const LAYOUTS = {
  standard: { size: 49, top: 248, backLeft: 1742, forwardLeft: 1823 },
  consistency: { size: 32, top: 152, backLeft: 1072, forwardLeft: 1122 },
  reviewBack: { size: 49, top: 248, backLeft: 1842, forwardLeft: null },
}

function Chevron({ dir, light = false }) {
  const color = light ? "#fff" : "#24aa4d"
  return (
    <svg width="14" height="22" viewBox="0 0 14 22" aria-hidden="true">
      {dir === "back" ? (
        <path
          d="M11 2L3 11l8 9"
          fill="none"
          stroke={color}
          strokeWidth="2.4"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      ) : (
        <path
          d="M3 2l8 9-8 9"
          fill="none"
          stroke={color}
          strokeWidth="2.4"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      )}
    </svg>
  )
}

export default function StageArrows({ layout = "standard", onBack, onForward, onNext, showNext = true }) {
  const cfg = LAYOUTS[layout] || LAYOUTS.standard
  const onFwd = onForward || onNext
  const { size, top, backLeft, forwardLeft } = cfg

  return (
    <>
      <button
        type="button"
        className="co-ov co-stage-arrow"
        style={{ left: backLeft, top, width: size, height: size }}
        onClick={onBack}
        aria-label="Back"
      >
        <Chevron dir="back" />
      </button>
      {showNext && forwardLeft != null ? (
        <button
          type="button"
          className="co-ov co-stage-arrow co-stage-arrow--forward"
          style={{ left: forwardLeft, top, width: size, height: size }}
          onClick={onFwd}
          aria-label="Next"
        >
          <Chevron dir="forward" light />
        </button>
      ) : null}
    </>
  )
}