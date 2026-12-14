import { createPortal } from "react-dom"

/**
 * Full-viewport processing overlay (portal). Must not live inside Stage — transform on the
 * stage freezes CSS animations and makes the scanner appear stuck.
 */
export default function ProcessingDialog({ open, progress }) {
  if (!open) return null

  return createPortal(
    <div className="co-dlgbg co-dlgbg-portal" role="dialog" aria-modal="true" aria-labelledby="co-processing-title">
      <div className="co-dlg">
        <h3 id="co-processing-title">Processing document</h3>
        <p style={{ color: "#555", marginTop: 0 }}>{progress?.fileName || "Uploading…"}</p>
        <div style={{ display: "flex", gap: 24, alignItems: "center" }}>
          <div className="co-scan" aria-hidden="true" />
          <div style={{ flex: 1, minWidth: 0 }}>
            <div style={{ fontSize: 20, fontWeight: 700, color: "#4b0a7d" }}>{progress?.title || "Working…"}</div>
            <div style={{ color: "#555", marginTop: 6 }}>{progress?.detail || "\u00a0"}</div>
            <div className="co-bar">
              <i style={{ width: `${Math.round((progress?.pct || 0) * 100)}%` }} />
            </div>
          </div>
        </div>
      </div>
    </div>,
    document.body,
  )
}