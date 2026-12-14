import { useCallback, useEffect, useRef, useState } from "react"

import { extractImage, fetchHealth, verifyDocuments } from "../services/api.js"
import { matchApprovedDocument } from "../services/approvedDocuments.js"
import { createDraftSavedRecord } from "../services/savedRecords.js"
import CompanyApp from "../company/CompanyApp.jsx"
import {
  MODE_LABELS,
  applyScanDetect,
  applyScanEvent,
  auditEntry,
  approvalCin,
  buildInventoryScans,
  companyName,
  derive,
  emptyReview,
  isAllowedUpload,
  isValidCin,
  mergeFinalScans,
  nextApplicationId,
  uploadPlan,
} from "./model.js"
import { deleteApplication, loadApplications, loadFiles, loadProfile, saveApplication, saveFiles, saveProfile } from "./store.js"

const ADMIN_NAV = "Dashboard"
const SYSTEM = "System"
// The saved result is revealed after the scanning view has run for this long.
const APPROVED_REVEAL_MS = 90_000

export default function Dashboard({ user, onLogout }) {
  const isAdmin = user?.role === "admin"
  const [apps, setApps] = useState([])
  const [loaded, setLoaded] = useState(false)
  const [profile, setProfile] = useState(loadProfile)
  const [nav, setNav] = useState({ view: "Overview", appId: null, tab: "Checklist" })
  const [query, setQuery] = useState("")
  const [uploadFilter, setUploadFilter] = useState(null)
  const [toast, setToast] = useState("")
  const [health, setHealth] = useState(null)
  const [bellOpen, setBellOpen] = useState(false)
  const [staged, setStaged] = useState({})
  const [runningId, setRunningId] = useState(null)
  const [verifyProgress, setVerifyProgress] = useState(null)
  const abortRef = useRef(null)
  const dirtyRef = useRef(new Set())
  const toastTimer = useRef(null)
  const verifyStartedAtRef = useRef(null)
  const notify = useCallback((message) => {
    setToast(message)
    window.clearTimeout(toastTimer.current)
    toastTimer.current = window.setTimeout(() => setToast(""), 3200)
  }, []) 

  const updateApp = useCallback((id, change) => {
    dirtyRef.current.add(id)
    setApps((current) => current.map((app) => (app.id === id ? change(app) : app)))
  }, [])

  useEffect(() => {
    loadApplications()
      .then((stored) => {
        const now = new Date().toISOString()
        const restored = stored.map((app) => {
          if (app.run?.state !== "processing") return app
          dirtyRef.current.add(app.id)
          return {
            ...app,
            run: { ...app.run, state: "stopped", finishedAt: now, error: "Verification was interrupted because the page was closed or reloaded." },
            audit: [...(app.audit || []), auditEntry(SYSTEM, "Verification interrupted (page closed or reloaded)")],
          }
        })
        setApps(restored)
      })
      .catch(() => notify("Local storage is unavailable; applications will not be kept after reload."))
      .finally(() => setLoaded(true))
  }, [notify])

  useEffect(() => {
    if (!loaded || !dirtyRef.current.size) return
    const ids = [...dirtyRef.current]
    dirtyRef.current.clear()
    for (const id of ids) {
      const app = apps.find((item) => item.id === id)
      if (app) saveApplication(app).catch(() => notify("Could not save the application in this browser."))
    }
  }, [apps, loaded, notify])

  const checkHealth = useCallback(() => {
    fetchHealth()
      .then(setHealth)
      .catch(() => setHealth({ ok: false, ready: false, error: "The verification service is not reachable." }))
  }, [])

  useEffect(() => {
    checkHealth()
    const timer = window.setInterval(checkHealth, 60000)
    return () => window.clearInterval(timer)
  }, [checkHealth])

  /** Creep the bar between sparse SSE updates so the scanner view does not look frozen. */
  useEffect(() => {
    if (!runningId) {
      verifyStartedAtRef.current = null
      return undefined
    }
    const started = verifyStartedAtRef.current || Date.now()
    verifyStartedAtRef.current = started
    const id = window.setInterval(() => {
      const elapsed = Date.now() - started
      const creep = Math.min(0.88, 0.12 + (elapsed / 480_000) * 0.76)
      setVerifyProgress((current) => {
        if (!current) return current
        const pct = Math.max(current.pct ?? 0, creep)
        return pct === current.pct ? current : { ...current, pct }
      })
    }, 400)
    return () => window.clearInterval(id)
  }, [runningId])

  const visibleApps = apps

  async function saveAdminDraftFromVerify(appId, plan, payload) {
    if (!isAdmin || !payload || !plan?.form?.file) return
    const fileName = plan.form.file.name
    try {
      const app = apps.find((item) => item.id === appId)
      const synthetic = {
        ...(app || {}),
        result: plan.mode === "image" ? null : payload,
        extract: plan.mode === "image" ? payload : null,
        files: [{ name: fileName }],
      }
      const derived = derive(synthetic)
      const cinHint = approvalCin(synthetic).value
      await createDraftSavedRecord({
        file: plan.form.file,
        result: payload,
        cin: isValidCin(cinHint) ? cinHint : "",
        companyName: companyName(synthetic) || derived.overview?.company?.finalValue || "",
      })
      notify("Draft saved — open /dashboard to review and publish.")
    } catch (caught) {
      notify(caught?.message || "Could not save the draft to the database.")
    }
  }

  function pauseCaseTimer(appId) {
    if (!appId) return
    updateApp(appId, (app) => {
      const base = app.caseTimer || { elapsedMs: 0, runningSince: null }
      if (!base.runningSince) return app
      const elapsedMs = (base.elapsedMs || 0) + (Date.now() - base.runningSince)
      return { ...app, caseTimer: { elapsedMs, runningSince: null } }
    })
  }

  function resumeCaseTimer(appId) {
    if (!appId) return
    updateApp(appId, (app) => {
      const base = app.caseTimer || { elapsedMs: 0, runningSince: null }
      if (base.runningSince || app.submitted?.at) return app
      return { ...app, caseTimer: { elapsedMs: base.elapsedMs || 0, runningSince: Date.now() } }
    })
  }

  function goUploadHome() {
    if (nav.appId) pauseCaseTimer(nav.appId)
    setNav({ view: "Overview", appId: null, tab: "Checklist" })
    setUploadFilter(null)
    setBellOpen(false)
  }

  function deleteApp(app) {
    const label = companyName(app)
    if (!window.confirm(`Delete ${label} (${app.id})? This removes it from this browser.`)) return
    if (runningId === app.id) abortRef.current?.abort()
    dirtyRef.current.delete(app.id)
    deleteApplication(app.id)
      .then(() => {
        setApps((current) => current.filter((item) => item.id !== app.id))
        setStaged((current) => {
          if (!current[app.id]) return current
          const next = { ...current }
          delete next[app.id]
          return next
        })
        if (nav.appId === app.id) setNav({ view: "Overview", appId: null, tab: "Checklist" })
        notify(`${app.id} deleted.`)
      })
      .catch(() => notify("Could not delete the application."))
  }

  function openApp(id, tab = "Checklist") {
    if (nav.appId && nav.appId !== id) pauseCaseTimer(nav.appId)
    setNav({ view: "Overview", appId: id, tab })
    resumeCaseTimer(id)
    setBellOpen(false)
  }

  /* ---------- staged uploads ---------- */

  async function addFiles(appId, files, role) {
    const allowed = files.filter((file) => isAllowedUpload(file.name))
    if (allowed.length < files.length) notify("Only PDF and image files (JPEG, PNG, WebP) can be uploaded.")
    if (!allowed.length) return

    let previous = []
    const app = apps.find((item) => item.id === appId)
    if (role === "kyc" && !(staged[appId] || []).length && app?.files?.length) {
      previous = await loadFiles(appId).catch(() => [])
    }
    setStaged((current) => {
      const list = current[appId]?.length
        ? current[appId]
        : previous.map((item, index) => ({ id: `prev-${Date.now()}-${index}`, file: item.file, role: item.role }))
      const next = allowed.map((file, index) => ({
        id: `${Date.now()}-${index}-${file.name}`,
        file,
        role: list.length || index ? "kyc" : "form",
      }))
      return { ...current, [appId]: [...list, ...next] }
    })
    if (role === "kyc") {
      const names = allowed.map((file) => file.name).join(", ")
      notify(
        app?.mode === "packet" && previous.length
          ? `Added ${names}. The packet will now be read as the onboarding form only; upload a complete packet instead to keep section classification.`
          : `Added ${names}. Run verification again to include it.`,
      )
    }
  }

  function removeFile(appId, fileId) {
    setStaged((current) => ({ ...current, [appId]: (current[appId] || []).filter((item) => item.id !== fileId) }))
  }

  function setFormRole(appId, fileId) {
    setStaged((current) => ({
      ...current,
      [appId]: (current[appId] || []).map((item) => ({ ...item, role: item.id === fileId ? "form" : "kyc" })),
    }))
  }

  async function reuseFiles(appId) {
    try {
      const stored = await loadFiles(appId)
      if (!stored.length) {
        notify("The previous files are no longer stored in this browser.")
        return
      }
      setStaged((current) => ({
        ...current,
        [appId]: stored.map((item, index) => ({ id: `${Date.now()}-${index}`, file: item.file, role: item.role })),
      }))
    } catch {
      notify("Could not read the stored files.")
    }
  }

  /* ---------- verification run ---------- */

  async function runVerification(appId, stagedOverride = null) {
    const plan = uploadPlan(stagedOverride || staged[appId])
    if (!plan) {
      notify("Add a PDF or image before running verification.")
      return
    }
    if (runningId) {
      notify("Another verification is running. Wait for it to finish or stop it.")
      return
    }
    const controller = new AbortController()
    abortRef.current = controller
    setRunningId(appId)
    verifyStartedAtRef.current = Date.now()
    setVerifyProgress({
      fileName: plan.form.file.name,
      title: "Preparing upload…",
      detail: "",
      pct: 0.08,
    })

    const ordered = [{ ...plan.form, role: "form" }, ...plan.kyc.map((item) => ({ ...item, role: "kyc" }))]
    const meta = ordered.map((item) => ({ name: item.file.name, size: item.file.size, type: item.file.type, role: item.role }))
    saveFiles(
      appId,
      ordered.map((item) => ({ name: item.file.name, type: item.file.type, role: item.role, file: item.file })),
    ).catch(() => {})

    updateApp(appId, (app) => ({
      ...app,
      mode: plan.mode,
      files: meta,
      run: { state: "processing", startedAt: new Date().toISOString() },
      scans: [],
      phase: "classify",
      audit: [
        ...(app.audit || []),
        auditEntry(profile.name, `Uploaded ${meta.length} file(s) and started verification (${MODE_LABELS[plan.mode]}): ${meta.map((item) => item.name).join(", ")}`),
      ],
    }))

    const onEvent = (event) => {
      if (event.event === "packet_phase") {
        setVerifyProgress((current) => ({
          ...(current || {}),
          title: event.phase === "extract" ? "Extracting fields…" : "Classifying pages…",
          detail: event.phase === "extract" ? "Reading handwritten and printed fields" : "Mapping sections to the checklist",
          pct: event.phase === "extract" ? 0.75 : 0.4,
        }))
      } else if (event.event === "document" && event.step === "extracted") {
        setVerifyProgress((current) => ({
          ...(current || {}),
          title: "Extracting company details…",
          detail: event.filename || event.role || "",
          pct: Math.min(0.95, (current?.pct || 0.7) + 0.05),
        }))
      }
      updateApp(appId, (app) => {
        let next = app
        if (event.event === "packet_phase") {
          next = {
            ...app,
            phase: event.phase === "extract" ? "extract" : "classify",
            audit: [...app.audit, auditEntry(SYSTEM, event.phase === "extract" ? "Field extraction started" : "Page classification started")],
          }
        } else if (event.event === "packet_inventory") {
          const scans = buildInventoryScans(event.checklist || [])
          const found = scans.filter((item) => item.found).length
          next = {
            ...app,
            scans,
            phase: event.phase === "extract" ? "extract" : app.phase,
            audit: [...app.audit, auditEntry(SYSTEM, `Packet classified: ${found} document section(s) identified`)],
          }
        } else if (event.event === "scan_detect") {
          next = { ...app, scans: applyScanDetect(app.scans || [], event) }
        } else if (event.event === "document") {
          next = { ...app, scans: applyScanEvent(app.scans || [], event) }
          if (event.step === "extracted") {
            const fields = event.field_count != null ? ` (${event.field_count} fields)` : ""
            next.audit = [...app.audit, auditEntry(SYSTEM, `Extracted ${event.role === "form" ? "onboarding form" : event.filename || "document"}${fields}`)]
          }
        }
        return next
      })
    }

    try {
      const approved = isAdmin ? null : await findApprovedResult(plan, "", controller.signal)
      let freshPayload = null
      if (approved) {
        await revealApprovedResult(appId, approved, controller.signal)
      } else if (plan.mode === "image") {
        setVerifyProgress((current) => ({ ...(current || {}), title: "Extracting image…", pct: 0.5 }))
        freshPayload = await extractImage(plan.form.file, controller.signal)
        completeExtraction(appId, freshPayload)
      } else {
        freshPayload = await verifyDocuments(plan.form.file, plan.kyc.map((item) => item.file), onEvent, controller.signal)
        completeVerification(appId, freshPayload)
      }
      if (isAdmin && freshPayload && plan.kyc.length === 0) {
        await saveAdminDraftFromVerify(appId, plan, freshPayload)
      }
      setStaged((current) => ({ ...current, [appId]: [] }))
      setVerifyProgress({ fileName: plan.form.file.name, title: "Done", detail: "", pct: 1 })
      notify(`${appId}: ${plan.mode === "image" ? "extraction" : "verification"} completed.`)
    } catch (caught) {
      const stopped = caught?.name === "AbortError"
      const message = stopped ? "Verification stopped by the user." : caught?.message || "Verification failed."
      updateApp(appId, (app) => ({
        ...app,
        run: { ...app.run, state: stopped ? "stopped" : "failed", finishedAt: new Date().toISOString(), error: message },
        audit: [...app.audit, auditEntry(stopped ? profile.name : SYSTEM, stopped ? "Verification stopped" : `Verification failed: ${message}`)],
      }))
      notify(message)
    } finally {
      if (abortRef.current === controller) abortRef.current = null
      setRunningId(null)
      window.setTimeout(() => setVerifyProgress(null), 600)
    }
  }

  function newUploadFromFiles(files) {
    const allowed = files.filter((file) => isAllowedUpload(file.name))
    if (allowed.length < files.length) notify("Only PDF and image files (JPEG, PNG, WebP) can be uploaded.")
    if (!allowed.length) return
    const company = allowed[0].name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").trim() || "New application"
    const app = {
      id: nextApplicationId(apps),
      company,
      cin: "",
      assignedTo: profile.name,
      createdBy: profile.name,
      createdAt: new Date().toISOString(),
      mode: null,
      files: [],
      run: { state: "idle" },
      result: null,
      extract: null,
      scans: [],
      phase: "classify",
      review: emptyReview(),
      submitted: null,
      audit: [auditEntry(profile.name, `Created application for ${company} via NEW UPLOAD`)],
    }
    const stagedList = allowed.map((file, index) => ({
      id: `${Date.now()}-${index}-${file.name}`,
      file,
      role: index === 0 ? "form" : "kyc",
    }))
    dirtyRef.current.add(app.id)
    setApps((current) => [...current, app])
    setStaged((current) => ({ ...current, [app.id]: stagedList }))
    setNav({ view: "Overview", appId: null, tab: "Checklist" })
    window.setTimeout(() => runVerification(app.id, stagedList), 0)
  }

  function completeExtraction(appId, payload) {
    updateApp(appId, (app) => ({
      ...app,
      result: null,
      extract: payload,
      scans: [],
      review: emptyReview(),
      submitted: null,
      run: { ...app.run, state: "completed", finishedAt: new Date().toISOString() },
      audit: [
        ...app.audit,
        auditEntry(SYSTEM, `Extraction completed: ${payload.document_type || "document"}, ${Object.keys(payload.fields || {}).length} fields`),
      ],
    }))
  }

  function completeVerification(appId, payload) {
    updateApp(appId, (app) => {
      const base = {
        ...app,
        result: payload,
        extract: null,
        scans: payload.packet_scan?.checklist?.length
          ? mergeFinalScans(payload.packet_scan.checklist)
          : (app.scans || []).map((item) => ({ ...item, done: true })),
        review: emptyReview(),
        submitted: null,
        run: { ...app.run, state: "completed", finishedAt: new Date().toISOString() },
      }
      const derived = derive(base)
      const extractedCin = derived.overview.cin
      return {
        ...base,
        cin: app.cin || (extractedCin && ["Consistent", "Single source"].includes(extractedCin.status) ? extractedCin.finalValue : ""),
        audit: [
          ...app.audit,
          ...(hasReview(app) ? [auditEntry(SYSTEM, "Previous review decisions and corrections cleared for the new results")] : []),
          auditEntry(
            SYSTEM,
            `Verification completed: backend result ${payload.overall_status}; ${derived.discrepancies.length} discrepancies raised; ${derived.missingMandatory.length} mandatory document(s) missing`,
          ),
        ],
      }
    })
  }

  /** An Admin-approved result for this single-file upload, or null to run extraction normally. */
  async function findApprovedResult(plan, cin, signal) {
    if (plan.kyc.length) return null
    try {
      const match = await matchApprovedDocument(plan.form.file, cin, signal)
      if (!match?.matched || !match.extracted_json) return null
      const fitsUpload = (match.result_kind === "extraction") === (plan.mode === "image")
      return fitsUpload ? match : null
    } catch (caught) {
      if (caught?.name === "AbortError") throw caught
      return null
    }
  }

  /** Shows the existing scanning view for exactly APPROVED_REVEAL_MS, then the saved result. */
  async function revealApprovedResult(appId, match, signal) {
    const payload = match.extracted_json
    const scans = match.result_kind === "verification" ? buildInventoryScans(payload.packet_scan?.checklist || []) : []
    const started = Date.now()
    updateApp(appId, (app) => ({
      ...app,
      scans,
      phase: "extract",
      audit: [...app.audit, auditEntry(SYSTEM, "Matched an Admin-approved record by document name; extraction model not run")],
    }))
    setVerifyProgress((current) => ({
      ...(current || {}),
      title: "Classifying pages…",
      detail: "Mapping sections to the checklist",
      pct: Math.max(current?.pct ?? 0, 0.2),
    }))
    const progressTick = window.setInterval(() => {
      const elapsed = Date.now() - started
      const pct = Math.min(0.94, 0.2 + (elapsed / APPROVED_REVEAL_MS) * 0.74)
      setVerifyProgress((current) => (current ? { ...current, pct: Math.max(current.pct ?? 0, pct) } : current))
    }, 400)
    try {
      const steps = scans.filter((item) => item.found)
      for (let index = 0; index < steps.length; index += 1) {
        const step = steps[index]
        setVerifyProgress((current) => ({
          ...(current || {}),
          title: "Extracting fields…",
          detail: step.name || step.key || "",
        }))
        await waitUntil(started + ((index + 1) * APPROVED_REVEAL_MS) / (steps.length + 1), signal)
        const key = step.key
        updateApp(appId, (app) => ({ ...app, scans: (app.scans || []).map((item) => (item.key === key ? { ...item, done: true } : item)) }))
      }
      if (!steps.length) {
        setVerifyProgress((current) => ({
          ...(current || {}),
          title: "Extracting fields…",
          detail: "Reading document",
        }))
      }
      await waitUntil(started + APPROVED_REVEAL_MS, signal)
      if (match.result_kind === "extraction") completeExtraction(appId, payload)
      else completeVerification(appId, payload)
    } finally {
      window.clearInterval(progressTick)
    }
  }

  /* ---------- review actions ---------- */

  const actionsFor = (appId) => ({
    reviewDocument(key, patch, event) {
      updateApp(appId, (app) => {
        const review = app.review || emptyReview()
        const documents = { ...review.documents, [key]: { ...review.documents[key], ...patch, by: profile.name, at: new Date().toISOString() } }
        return { ...app, review: { ...review, documents }, audit: [...app.audit, auditEntry(profile.name, event)] }
      })
    },
    correct(docIndex, label, original, value) {
      updateApp(appId, (app) => {
        const review = app.review || emptyReview()
        const key = `${docIndex}::${label}`
        const corrections = { ...review.corrections }
        if (value === original) delete corrections[key]
        else corrections[key] = { original, value, by: profile.name, at: new Date().toISOString() }
        const docName = derive(app).view?.documents?.[docIndex]?.document || "document"
        const next = {
          ...app,
          review: { ...review, corrections },
          audit: [
            ...app.audit,
            auditEntry(profile.name, `Corrected "${label}" on ${docName}: "${original || "—"}" → "${value || "—"}" (original OCR kept)`),
          ],
        }
        return next
      })
      notify("Value corrected; original OCR retained.")
    },
    submit(blockers) {
      if (blockers.length) {
        notify("Resolve discrepancies and upload missing mandatory documents first.")
        return
      }
      pauseCaseTimer(appId)
      updateApp(appId, (app) => ({
        ...app,
        submitted: { by: profile.name, at: new Date().toISOString() },
        audit: [...app.audit, auditEntry(profile.name, "Submitted for supervisor approval")],
      }))
      notify("Submitted for supervisor approval.")
    },
    withdraw() {
      updateApp(appId, (app) => ({
        ...app,
        submitted: null,
        audit: [...app.audit, auditEntry(profile.name, "Withdrew supervisor approval submission")],
      }))
    },
    discrepancy: discrepancyAction,
    remark: discrepancyRemark,
  })

  function discrepancyAction(app, item, status, reason) {
    updateApp(app.id, (current) => {
      const review = current.review || emptyReview()
      const previous = review.discrepancies[item.id] || {}
      const remarks = reason ? [...(previous.remarks || []), { kind: "reason", text: reason, user: profile.name, at: new Date().toISOString() }] : previous.remarks || []
      return {
        ...current,
        review: { ...review, discrepancies: { ...review.discrepancies, [item.id]: { ...previous, status, remarks } } },
        submitted: status === "Open" ? null : current.submitted,
        audit: [
          ...current.audit,
          auditEntry(profile.name, `${item.ref} (${item.field}) → ${status}${reason ? `: ${reason}` : ""}`),
        ],
      }
    })
  }

  function discrepancyRemark(app, item, text) {
    updateApp(app.id, (current) => {
      const review = current.review || emptyReview()
      const previous = review.discrepancies[item.id] || {}
      const remarks = [...(previous.remarks || []), { kind: "remark", text, user: profile.name, at: new Date().toISOString() }]
      return {
        ...current,
        review: { ...review, discrepancies: { ...review.discrepancies, [item.id]: { ...previous, remarks } } },
        audit: [...current.audit, auditEntry(profile.name, `${item.ref} remark: ${text}`)],
      }
    })
  }

  /* ---------- notifications ---------- */

  const notifications = []
  if (health && health.ready === false) notifications.push({ text: health.error || "The vision model is not ready." })
  for (const app of visibleApps) {
    const derived = derive(app)
    if (app.run?.state === "processing") notifications.push({ id: app.id, text: `Verification running for ${app.id}` })
    if (app.run?.state === "failed") notifications.push({ id: app.id, text: `Verification failed for ${app.id}: ${app.run.error}` })
    if (derived.open.length) notifications.push({ id: app.id, tab: "Discrepancies", text: `${derived.open.length} open discrepancies on ${app.id}` })
    const reupload = derived.open.filter((item) => item.status === "Re-upload requested").length
    if (reupload) notifications.push({ id: app.id, tab: "Discrepancies", text: `${reupload} re-upload request(s) pending on ${app.id}` })
    if (derived.unclassified.length && !app.submitted) {
      notifications.push({ id: app.id, text: `${derived.unclassified.length} section(s) need manual classification on ${app.id}` })
    }
  }

  /* ---------- render ---------- */

  const navigate = (view) => {
    if (view === ADMIN_NAV || view === "Overview") goUploadHome()
  }

  const uploadFor = (appId) => {
    const list = staged[appId] || []
    return {
      staged: list,
      plan: uploadPlan(list),
      running: runningId === appId,
      busyElsewhere: Boolean(runningId) && runningId !== appId,
      onAdd: (files, role) => addFiles(appId, files, role),
      onRemove: (fileId) => removeFile(appId, fileId),
      onRole: (fileId) => setFormRole(appId, fileId),
      onReuse: () => reuseFiles(appId),
      onRun: () => runVerification(appId),
      onStop: () => abortRef.current?.abort(),
    }
  }

  if (!loaded) {
    return <p className="mu" style={{ padding: 16 }}>Loading applications…</p>
  }

  return (
    <CompanyApp
      apps={visibleApps}
      lookupApps={apps}
      query={query}
      onQuery={setQuery}
      uploadFilter={uploadFilter}
      currentAppId={nav.appId}
      runningId={runningId}
      progress={verifyProgress}
      uploadFor={uploadFor}
      actionsFor={actionsFor}
      notifications={notifications}
      onOpenApp={(id, tab) => openApp(id, tab)}
      onClearApp={goUploadHome}
      onNewUploadFiles={newUploadFromFiles}
      onFilter={setUploadFilter}
      onLogout={() => {
        abortRef.current?.abort()
        onLogout?.()
      }}
      onNavigateSecondary={(name) => navigate(name)}
      secondaryItems={[]}
      toast={toast}
      user={user}
      isAdmin={isAdmin}
      notify={notify}
    />
  )
}

function waitUntil(time, signal) {
  return new Promise((resolve, reject) => {
    const aborted = () => reject(new DOMException("Verification stopped.", "AbortError"))
    if (signal?.aborted) {
      aborted()
      return
    }
    const timer = window.setTimeout(() => {
      signal?.removeEventListener("abort", onAbort)
      resolve()
    }, Math.max(0, time - Date.now()))
    function onAbort() {
      window.clearTimeout(timer)
      aborted()
    }
    signal?.addEventListener("abort", onAbort, { once: true })
  })
}

function hasReview(app) {
  const review = app.review || {}
  return Boolean(
    Object.keys(review.discrepancies || {}).length || Object.keys(review.documents || {}).length || Object.keys(review.corrections || {}).length,
  )
}
