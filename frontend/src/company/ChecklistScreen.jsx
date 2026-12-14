import { useRef, useState } from "react"

import { toChecklistGroups } from "./adapters.js"
import PageNav from "./PageNav.jsx"
import "./checklist-pages.css"

function checklistStatus(item) {
  if (!item.found) return { label: "Not Upload", className: "co-st-r" }
  if (item.needsReview || item.status === "Discrepancy Found") {
    return { label: "Discrepant", className: "co-st-a" }
  }
  if (item.status === "Verified" || item.status === "Completed") {
    return { label: "Completed", className: "co-st-g" }
  }
  return { label: item.status || "–", className: "co-st-b" }
}

function groupClosed(closed, group, index) {
  if (Object.prototype.hasOwnProperty.call(closed, group.id)) return closed[group.id]
  return index > 0
}

export default function ChecklistScreen({ derived, upload, onOpenViewer, onPrevious }) {
  const [closed, setClosed] = useState({})
  const fileRef = useRef(null)
  const groups = toChecklistGroups(derived)
  const previewItem = groups
    .flatMap((group) => group.items)
    .find((item) => item.found && item.sectionIndex != null)

  return (
    <section className="ck-page">
      <header className="ck-head">
        <div className="ck-title">
          <h1>Document Checklist</h1>
          <p>Verify the documents required for the company account opening.</p>
        </div>
        <PageNav onPrevious={onPrevious} onNext={() => onOpenViewer?.(previewItem?.sectionIndex ?? null)} />
      </header>
      <div className="ck-panel co-ck">
        {groups.length ? (
          groups.map((group, index) => {
            const isClosed = groupClosed(closed, group, index)
            const found = group.items.filter((item) => item.found).length
            return (
              <div className="grp" key={group.id}>
                <button
                  type="button"
                  className={isClosed ? "gh" : "gh open"}
                  onClick={() => setClosed((state) => ({ ...state, [group.id]: !isClosed }))}
                >
                  <span className={isClosed ? "ck-chev closed" : "ck-chev"} aria-hidden="true" />
                  <span>
                    {"ABCDEF"[index] || "•"}. {group.title}
                  </span>
                  <small>
                    Pages ({found}/{group.items.length})
                  </small>
                </button>
                {isClosed ? null : (
                  <>
                    <div className="co-g5 co-chd">
                      <div>Documents</div>
                      <div>Pages</div>
                      <div>Status</div>
                      <div>Issues</div>
                      <div>Actions</div>
                    </div>
                    {group.items.map((item) => {
                      const status = checklistStatus(item)
                      return (
                        <div className="co-g5 co-crw" key={item.key}>
                          <div>{item.label}</div>
                          <div>{item.pages || "–"}</div>
                          <div>
                            <span className={status.className}>{status.label}</span>
                          </div>
                          <div>{item.issues || 0}</div>
                          <div>
                            {item.found ? (
                              <button
                                type="button"
                                className={`co-abtn ${item.needsReview ? "rv" : "vw"}`}
                                onClick={() => onOpenViewer(item.sectionIndex)}
                              >
                                {item.needsReview ? "Review" : "View"}
                              </button>
                            ) : (
                              <button
                                type="button"
                                className="co-abtn up"
                                onClick={() => fileRef.current?.click()}
                                disabled={upload?.running || upload?.busyElsewhere}
                              >
                                Upload
                              </button>
                            )}
                          </div>
                        </div>
                      )
                    })}
                  </>
                )}
              </div>
            )
          })
        ) : (
          <p className="ck-empty">Upload documents and run verification to build the checklist.</p>
        )}
      </div>
      {upload?.plan && !upload.running ? (
        <div className="ck-actions">
          <button type="button" className="co-btn p" disabled={upload.busyElsewhere} onClick={() => upload.onRun?.()}>
            {derived?.hasView ? "Run verification again" : "Run verification"}
          </button>
          {upload.busyElsewhere ? <span>Another case is verifying. Wait until it finishes.</span> : null}
        </div>
      ) : null}
      {upload?.running ? (
        <div className="ck-actions">
          <span>Verification is running…</span>
          {upload.onStop ? (
            <button type="button" className="co-btn" onClick={() => upload.onStop()}>
              Stop
            </button>
          ) : null}
        </div>
      ) : null}
      <input
        ref={fileRef}
        type="file"
        multiple
        accept=".pdf,.jpg,.jpeg,.png,.webp,application/pdf,image/jpeg,image/png,image/webp"
        hidden
        onChange={(event) => {
          const list = event.target.files
          if (list?.length && upload?.onAdd) upload.onAdd(list)
          event.target.value = ""
        }}
      />
    </section>
  )
}
