import { useEffect, useState } from "react"

import { caseInfo, caseMilestones, caseTimerElapsedMs, caseTimerTicking, elapsedTimerParts, formatStepTime } from "./adapters.js"
import { fetchedCompanyName, sidebarFacts, sidebarPanels, STATIC_CASE_PANELS } from "./sidebarFacts.js"
import { ContactIcons, PersonIcon } from "./uploadIcons.jsx"
import "./upload-summary.css"

const TICK_LABELS = ["Days", "Hours", "Minutes", "Seconds"]

const STAGE_NAV = [
  { id: "upload", label: "Upload" },
  { id: "checklist", label: "Document Checklist" },
  { id: "consistency", label: "Consistency Checks" },
  { id: "review", label: "Final Review" },
]

const SIDE_FIELDS = [
  ["CPC NUMBER", "cpc"],
  ["PRODUCT TYPE", "productType"],
  ["PRODUCT CODE", "productCode"],
  ["PRODUCT NAME", "productName"],
  ["ENTITY TYPE", "entityType"],
  ["CIN", "cin"],
]

/** Header icons (Feather outlines, drawn inline so no icon package is needed). */
function Glyph({ children }) {
  return (
    <svg
      viewBox="0 0 24 24"
      width="1em"
      height="1em"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {children}
    </svg>
  )
}

const SearchGlyph = () => (
  <Glyph>
    <circle cx="11" cy="11" r="8" />
    <line x1="21" y1="21" x2="16.65" y2="16.65" />
  </Glyph>
)

const BellGlyph = () => (
  <Glyph>
    <path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9" />
    <path d="M13.73 21a2 2 0 0 1-3.46 0" />
  </Glyph>
)

const PowerGlyph = () => (
  <Glyph>
    <path d="M18.36 6.64a9 9 0 1 1-12.73 0" />
    <line x1="12" y1="2" x2="12" y2="12" />
  </Glyph>
)

function pad2(value) {
  return String(value).padStart(2, "0")
}

function newestFirst(apps) {
  return [...(apps || [])].sort((a, b) => String(b.createdAt || "").localeCompare(String(a.createdAt || "")))
}

function caseForSidebar(apps, currentApp) {
  if (currentApp) return currentApp
  for (const app of newestFirst(apps)) {
    if (fetchedCompanyName(app)) return app
    if (Object.values(sidebarFacts(app)).some(Boolean)) return app
    if (Object.values(sidebarPanels(app)).some(Boolean)) return app
  }
  return null
}

function Chip({ value, placeholder, wide = false, icons = false }) {
  const filled = Boolean(value)
  const className = [wide ? "wide" : "", icons ? "with-icons" : "", filled ? "filled" : ""].filter(Boolean).join(" ")
  return (
    <span className={className}>
      {filled ? value : placeholder}
      {icons ? <ContactIcons /> : null}
    </span>
  )
}

/**
 * Upload page frame: purple header, case side panel, stage stepper. Layout only; every action
 * (search, notifications, logout, opening a case) is handed in by CompanyApp, as before.
 */
export default function CompanyShell({ apps, currentApp, chrome, stage, onOpenStage, children }) {
  const record = caseForSidebar(apps, currentApp)
  const company = fetchedCompanyName(record) || "XXXX"
  const facts = sidebarFacts(record)
  const panels = currentApp ? STATIC_CASE_PANELS : null
  const info = caseInfo(record)
  const milestones = caseMilestones(info)
  const [now, setNow] = useState(() => Date.now())
  const [bellOpen, setBellOpen] = useState(false)
  const closedAt = info.steps[4]?.[1] || null
  const timerRunning = caseTimerTicking(record) && currentApp?.id === record?.id && !closedAt

  useEffect(() => {
    if (!timerRunning) return undefined
    const id = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(id)
  }, [timerRunning])

  const timer = elapsedTimerParts(caseTimerElapsedMs(record, now))
  const uploadDone = Boolean(info.steps[2]?.[1])
  const showCasePanels = Boolean(currentApp)
  const activeId = stage === "viewer" ? "checklist" : stage
  const isAdmin = chrome?.user?.role === "admin"
  const notifications = chrome?.notifications || []

  return (
    <div className="us-shell">
      <header className="us-header">
        <button type="button" className="us-logo-btn" aria-label="Home" onClick={() => chrome?.onHome?.()}>
          <img className="us-logo" src="/company/utkarsh_branding_logo.svg" alt="Utkarsh Small Finance Bank" draggable={false} />
          <span className="us-brand-sep" aria-hidden="true">
            {" "}
            | Maker{" "}
          </span>
        </button>
        <div className="us-tools">
          <form className="us-search" role="search" onSubmit={(event) => event.preventDefault()}>
            <input
              aria-label="Search"
              placeholder="Search"
              value={chrome?.query || ""}
              onChange={(event) => chrome?.onQuery?.(event.target.value)}
            />
            <button type="submit" aria-label="Search">
              <SearchGlyph />
            </button>
          </form>
          {chrome?.onOpenRawOcr ? (
            <button
              type="button"
              className="us-raw-hit"
              title="Raw OCR JSON"
              aria-label="Open raw structured OCR output"
              onClick={() => chrome.onOpenRawOcr()}
            />
          ) : null}
          <div className="us-bell">
            <button
              type="button"
              className="us-icon"
              aria-label="Notifications"
              aria-expanded={bellOpen}
              onClick={() => setBellOpen((open) => !open)}
            >
              <BellGlyph />
            </button>
            {bellOpen ? (
              <div className="us-menu" role="dialog" aria-label="Notifications">
                <div className="us-menu-meta">
                  {chrome?.user?.username} · {chrome?.user?.role || "user"}
                </div>
                {isAdmin ? (
                  <button
                    type="button"
                    onClick={() => {
                      chrome?.onNavigateSecondary?.("Dashboard")
                      setBellOpen(false)
                    }}
                  >
                    Dashboard
                  </button>
                ) : null}
                {isAdmin && notifications.length ? <div className="us-menu-divider" aria-hidden="true" /> : null}
                {notifications.length ? (
                  notifications.map((item, index) => (
                    <button
                      key={index}
                      type="button"
                      onClick={() => {
                        if (item.id) chrome?.onOpenNotification?.(item.id)
                        setBellOpen(false)
                      }}
                    >
                      {item.text}
                    </button>
                  ))
                ) : isAdmin ? null : (
                  <button type="button" onClick={() => setBellOpen(false)}>
                    No notifications.
                  </button>
                )}
              </div>
            ) : null}
          </div>
          <button type="button" className="us-icon us-power" aria-label="logout" onClick={() => chrome?.onLogout?.()}>
            <PowerGlyph />
            <span className="us-tip" role="tooltip">
              logout
            </span>
          </button>
        </div>
      </header>
      <div className="us-body">
        <aside className="us-side">
          <p className="us-side-label">Company Name</p>
          <p className="us-side-value">{company}</p>
          <dl className="us-fields">
            {SIDE_FIELDS.map(([label, key]) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd>{facts[key] || "-"}</dd>
              </div>
            ))}
          </dl>
          <div className="us-milestone-rail" aria-label="Application progress">
            <ol className="us-milestones">
              {milestones.map((step) => {
                const done = Boolean(step.at)
                return (
                  <li key={step.label} className={done ? "done" : ""}>
                    <span className="us-milestone-dot" aria-hidden="true">
                      {done ? "✓" : ""}
                    </span>
                    <span className="us-milestone-label">{step.label}</span>
                    <time className="us-milestone-time">{formatStepTime(step.at)}</time>
                  </li>
                )
              })}
            </ol>
          </div>
          <div className="us-time-card">
            <p className="us-time-card-title">Time since application received</p>
            <div className="us-ticks us-ticks-wide">
              {timer.map((part, index) => (
                <span key={TICK_LABELS[index]}>
                  <b>{pad2(part)}</b>
                  <small>{TICK_LABELS[index]}</small>
                </span>
              ))}
            </div>
          </div>
          {showCasePanels && panels ? (
            <>
              <section className="us-card">
                <h3>
                  <i>₹</i> IP Details
                </h3>
                <div className="us-chips">
                  <Chip value={panels.amount} placeholder="Amount" />
                  <Chip value={panels.valueDate} placeholder="Value date" />
                </div>
                <h4>Cheque details</h4>
                <div className="us-chips">
                  <Chip value={panels.cheque} placeholder="Cheque number" />
                  <Chip value={panels.accountNumber} placeholder="Account number" />
                  <Chip value={panels.accountName} placeholder="Account name" wide />
                </div>
              </section>
              <section className="us-card">
                <h3>
                  <PersonIcon /> Sourcer Details
                </h3>
                <div className="us-chips">
                  <Chip value={panels.lgCode} placeholder="LG Code" />
                  <Chip value={panels.lgName} placeholder="LG name" />
                  <Chip value={panels.lcCode} placeholder="LC Code" />
                  <Chip value={panels.lcName} placeholder="LC name" icons />
                  <Chip value={panels.branchCode} placeholder="Branch Code" />
                  <Chip value={`${panels.branchName}`} placeholder="Branch name" />
                  <Chip value={panels.manager} placeholder="Branch Manager name" wide icons />
                </div>
              </section>
            </>
          ) : null}
        </aside>
        <main className="us-main">
          <ol className="us-stepper">
            {STAGE_NAV.map((step, index) => {
              const active = step.id === activeId
              const enabled = step.id === "upload" || active || uploadDone
              return (
                <li key={step.id}>
                  <button
                    type="button"
                    className={active ? "active" : ""}
                    disabled={!enabled}
                    onClick={() => {
                      if (!enabled || step.id === stage) return
                      onOpenStage?.(record?.id, step.id)
                    }}
                  >
                    <span className="us-step-no">{index + 1}</span>
                    {step.label}
                  </button>
                </li>
              )
            })}
          </ol>
          {children}
        </main>
      </div>
      <footer className="us-foot" />
    </div>
  )
}
