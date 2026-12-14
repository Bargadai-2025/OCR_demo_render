import { Fragment, useEffect, useState } from "react"

import { caseInfo, caseTimerElapsedMs, caseTimerTicking, elapsedTimerParts, formatStepTime } from "./adapters.js"

const STEP_DOT_Y = [487.6, 552.4, 618, 684, 749.9]
const STEP_LABEL_Y = [480.4, 543.6, 609.5, 675.4, 741.4]
const ARC = 2 * Math.PI * 49

/** 3.svg sidebar is ~478 native units → ~294px when the 3118-wide SVG is shown at 1920. */
const COMPACT_RAIL = 296
const FULL_RAIL = 495

/**
 * Live case sidebar over company SVGs.
 *
 * SVGs already paint a sample sidebar. We clip an opaque rail so artwork cannot
 * bleed into the main stage, then draw one live sidebar (scaled on Consistency).
 */
export default function CaseSidebar({ app, compact = false }) {
  const info = caseInfo(app)
  const [now, setNow] = useState(() => Date.now())
  const endedAt = info.steps[4]?.[1] || null
  const rail = compact ? COMPACT_RAIL : FULL_RAIL
  const timerRunning = caseTimerTicking(app) && !endedAt

  useEffect(() => {
    if (!timerRunning) return undefined
    const id = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(id)
  }, [timerRunning])

  const timer = elapsedTimerParts(caseTimerElapsedMs(app, now))
  const pct = info.progress || 0

  return (
    <div
      className={`co-ov co-sidebar-rail${compact ? " co-sidebar-rail-compact" : ""}`}
      style={{ width: rail, height: compact ? 1234 : 1400 }}
      aria-hidden={!app ? true : undefined}
    >
      <div className={`co-sw${compact ? " co-sw-compact" : ""}`}>
        <div className="co-side-strip" />

        <div className={`co-side${!app ? " co-side-placeholder" : ""}`}>
          <div className="l" style={{ top: 9 }}>
            COMPANY NAME
          </div>
          <div className="n" style={{ top: 28 }}>
            {info.company}
          </div>
          <div className="b">{!app ? "—" : info.open ? "OPEN" : "CLOSED"}</div>
          <div className="l" style={{ top: 123, fontSize: 14 }}>
            CASE NUMBER
          </div>
          <div className="v" style={{ top: 145 }}>
            {info.caseNumber}
          </div>
          <div className="l" style={{ top: 190, fontSize: 14 }}>
            ENTITY TYPE
          </div>
          <div className="v" style={{ top: 212 }}>
            {info.entityType}
          </div>
          <div className="l" style={{ top: 257, fontSize: 14 }}>
            CIN
          </div>
          <div className="v" style={{ top: 278 }}>
            {info.cin}
          </div>
        </div>

        <div className="co-side-cover" />

        {info.steps.map(([label, ts], i) => {
          const done = Boolean(ts)
          const nextDone = Boolean(info.steps[i + 1]?.[1])
          return (
            <Fragment key={label}>
              {i < 4 ? (
                <div
                  className="co-side-line"
                  style={{
                    top: STEP_DOT_Y[i] + 9.5,
                    height: STEP_DOT_Y[i + 1] - STEP_DOT_Y[i] - 19,
                    background: nextDone ? "#5a0096" : "#806599",
                  }}
                />
              ) : null}
              <div className={`co-side-dot ${done ? "done" : ""}`} style={{ top: STEP_DOT_Y[i] - 9.3 }}>
                {done ? "✓" : ""}
              </div>
              <div className="co-side-step-label" style={{ top: STEP_LABEL_Y[i] - 15 }}>
                {label}
              </div>
              <div className="co-side-step-time" style={{ top: STEP_LABEL_Y[i] + 4 }}>
                {formatStepTime(ts)}
              </div>
            </Fragment>
          )
        })}

        <div className="co-side-progress">
          <svg width="165" height="165" style={{ position: "absolute", left: 0, top: 0 }} aria-hidden="true">
            <circle
              cx="83.7"
              cy="83"
              r="49"
              fill="none"
              stroke="#f1dcff"
              strokeWidth="10"
              strokeLinecap="round"
              strokeDasharray={`${(ARC * 0.75).toFixed(1)} ${ARC}`}
              transform="rotate(135 83.7 83)"
            />
            {pct ? (
              <circle
                cx="83.7"
                cy="83"
                r="49"
                fill="none"
                stroke="#5a0096"
                strokeWidth="10"
                strokeLinecap="round"
                strokeDasharray={`${((pct / 100) * ARC * 0.75).toFixed(1)} ${ARC}`}
                transform="rotate(135 83.7 83)"
              />
            ) : null}
          </svg>
          <div className="co-side-pct">
            {pct}
            <span>%</span>
          </div>
          <div className="co-side-pct-label">Progress</div>
          {["Days", "Hours", "Minutes", "Seconds"].map((label, i) => (
            <Fragment key={label}>
              <div className="co-side-tmv" style={{ left: 13.7 + i * 37.1 }}>
                {pad2(timer[i])}
              </div>
              <div className="co-side-tml" style={{ left: 13.7 + i * 37.1 - 6 }}>
                {label}
              </div>
            </Fragment>
          ))}
        </div>
      </div>
    </div>
  )
}

function timerParts(startMs, endMs) {
  if (!startMs) return [0, 0, 0, 0]
  let s = Math.max(0, Math.floor((endMs - startMs) / 1000))
  const d = Math.floor(s / 86400)
  s %= 86400
  const h = Math.floor(s / 3600)
  s %= 3600
  const m = Math.floor(s / 60)
  return [d, h, m, s % 60]
}

function pad2(n) {
  return String(n).padStart(2, "0")
}
