import { useEffect, useRef, useState } from "react"

/** Scaled 1920px company stage (matches index.html fit()). */
export default function Stage({ bg, height = 1171.3, children, className = "" }) {
  const wrapRef = useRef(null)
  const [scale, setScale] = useState(1)

  useEffect(() => {
    const el = wrapRef.current
    if (!el) return
    const update = () => setScale(el.clientWidth / 1920)
    update()
    const observer = new ResizeObserver(update)
    observer.observe(el)
    return () => observer.disconnect()
  }, [])

  return (
    <div className={`co-wrap ${className}`} ref={wrapRef} style={{ height: height * scale }}>
      <div className="co-stage" style={{ transform: `scale(${scale})` }}>
        <img className="bg" src={bg} alt="" draggable={false} />
        {children}
      </div>
    </div>
  )
}

export function Hotspot({ left, top, width, height, onClick, title, className = "", ...rest }) {
  return (
    <div
      className={`co-hot ${className}`.trim()}
      title={title}
      style={{ left, top, width, height }}
      onClick={onClick}
      role="button"
      tabIndex={0}
      {...rest}
      onKeyDown={(event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault()
          onClick?.()
        }
      }}
    />
  )
}
