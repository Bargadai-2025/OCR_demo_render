import { useCallback, useEffect, useRef, useState } from "react"
import { Link } from "react-router-dom"

import LoginPage from "../auth/LoginPage.jsx"
import { fetchCurrentUser, logout } from "../services/auth.js"
import { listSavedRecords } from "../services/savedRecords.js"
import AdminRecordPage from "./AdminRecordPage.jsx"
import "./admin.css"

export default function AdminPortal() {
  const [user, setUser] = useState(undefined)
  const [records, setRecords] = useState([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState("")
  const [toast, setToast] = useState(null)
  const [selectedId, setSelectedId] = useState(null)
  const toastTimer = useRef(null)

  const notify = useCallback((message, kind = "info") => {
    window.clearTimeout(toastTimer.current)
    setToast({ message, kind })
    toastTimer.current = window.setTimeout(() => setToast(null), kind === "success" ? 5000 : 3500)
  }, [])

  useEffect(() => () => window.clearTimeout(toastTimer.current), [])

  const toastView = toast ? (
    <div className={`admin-toast admin-toast-${toast.kind}`} role={toast.kind === "error" ? "alert" : "status"}>
      <span className="admin-toast-icon" aria-hidden="true">
        {toast.kind === "success" ? "✓" : toast.kind === "error" ? "!" : "i"}
      </span>
      <span>{toast.message}</span>
      <button type="button" className="admin-toast-close" aria-label="Dismiss notification" onClick={() => setToast(null)}>
        ×
      </button>
    </div>
  ) : null

  useEffect(() => {
    fetchCurrentUser()
      .then(setUser)
      .catch(() => setUser(null))
  }, [])

  const refresh = useCallback(() => {
    if (!user?.role || user.role !== "admin") return
    setLoading(true)
    listSavedRecords()
      .then((items) => {
        setRecords(items)
        setError("")
      })
      .catch((caught) => setError(caught?.message || "Could not load records."))
      .finally(() => setLoading(false))
  }, [user])

  useEffect(() => {
    refresh()
  }, [refresh])

  if (user === undefined) {
    return <p className="mu" style={{ padding: 16 }}>Checking sign-in…</p>
  }

  if (!user || user.role !== "admin") {
    return (
      <LoginPage
        notice="Admin sign-in is required for the data dashboard."
        onSignedIn={(signedIn) => {
          if (signedIn.role !== "admin") {
            notify("This area is for Admin accounts only.")
            logout().finally(() => setUser(null))
            return
          }
          setUser(signedIn)
        }}
      />
    )
  }

  if (selectedId) {
    return (
      <div className="admin-portal ops">
        {toastView}
        <AdminRecordPage
          recordId={selectedId}
          onBack={() => {
            setSelectedId(null)
            refresh()
          }}
          notify={notify}
        />
      </div>
    )
  }

  return (
    <div className="admin-portal ops">
      <header>
        <div>
          <h1 style={{ margin: 0 }}>Admin company records</h1>
          <p className="sm mu" style={{ margin: "4px 0 0" }}>
            Publish from here after editing. Operators match uploads by <b>packet file name</b> only.
          </p>
        </div>
        <div className="row" style={{ gap: 8 }}>
          <Link to="/">Operator workspace</Link>
          <button type="button" onClick={refresh} disabled={loading}>
            {loading ? "Loading…" : "Refresh"}
          </button>
          <button
            type="button"
            onClick={() => {
              logout().finally(() => setUser(null))
            }}
          >
            Sign out
          </button>
        </div>
      </header>
      {toastView}
      {error ? (
        <p className="sm" role="alert" style={{ color: "var(--er)" }}>
          {error}
        </p>
      ) : null}
      {!records.length && !loading ? (
        <p className="mu">
          No records yet. Upload a packet on the <Link to="/">operator home</Link> as Admin; after verification finishes, a draft
          appears here.
        </p>
      ) : (
        <table className="admin-table">
          <thead>
            <tr>
              <th>Packet name</th>
              <th>Company</th>
              <th>CIN</th>
              <th>Status</th>
              <th>Updated</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {records.map((row) => (
              <tr key={row.id}>
                <td>{row.document_name}</td>
                <td>{row.company_name || "—"}</td>
                <td>{row.cin && row.cin !== "-" ? row.cin : "—"}</td>
                <td>{row.status}</td>
                <td>{row.updated_at ? new Date(row.updated_at).toLocaleString() : "—"}</td>
                <td>
                  <button type="button" className="p" onClick={() => setSelectedId(row.id)}>
                    Open
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}