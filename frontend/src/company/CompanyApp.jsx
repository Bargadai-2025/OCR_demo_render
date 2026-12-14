import { useCallback, useEffect, useMemo, useRef, useState } from "react"

import "./company.css"
import ChecklistScreen from "./ChecklistScreen.jsx"
import ConsistencyPage from "./ConsistencyPage.jsx"
import FinalReviewScreen from "./FinalReviewScreen.jsx"
import CompanyShell from "./CompanyShell.jsx"
import UploadScreen from "./UploadScreen.jsx"
import ViewerScreen from "./ViewerScreen.jsx"
import ProcessingDialog from "./ProcessingDialog.jsx"
import RawOcrScreen from "./RawOcrScreen.jsx"
import { oneTabPerType, viewerTabIdForSectionIndex } from "../dashboard/documentTabs.js"
import { derive } from "../dashboard/model.js"

const STAGES = {
  upload: "upload",
  checklist: "checklist",
  viewer: "viewer",
  consistency: "consistency",
  review: "review",
  raw: "raw",
}

/**
 * Company HTML UI shell wired to live Dashboard state/APIs.
 * Visual chrome comes from stage SVGs; React only overlays data + controls.
 */
export default function CompanyApp({
  apps,
  lookupApps,
  query,
  onQuery,
  currentAppId,
  uploadFilter,
  runningId,
  progress,
  uploadFor,
  actionsFor,
  notifications,
  onOpenApp,
  onClearApp,
  onNewUploadFiles,
  onFilter,
  onLogout,
  onNavigateSecondary,
  secondaryItems,
  toast,
  user,
  isAdmin,
  notify,
}) {
  const [stage, setStage] = useState(STAGES.upload)
  const [stageHistory, setStageHistory] = useState([])
  const [docIndex, setDocIndex] = useState(0)
  const [reviewFocus, setReviewFocus] = useState(null)
  const prevAppIdRef = useRef(currentAppId)
  const pendingStageRef = useRef(null)

  const catalog = lookupApps || apps
  const currentApp = useMemo(
    () => (currentAppId ? catalog.find((app) => app.id === currentAppId) : null),
    [catalog, currentAppId],
  )
  const derived = currentApp ? derive(currentApp) : null
  const upload = currentApp ? uploadFor(currentApp.id) : null
  const actions = currentApp ? actionsFor(currentApp.id) : null
  const running = Boolean(runningId)

  useEffect(() => {
    document.querySelector(".co-body")?.scrollTo(0, 0)
  }, [stage])

  useEffect(() => {
    if (stage === STAGES.raw) {
      prevAppIdRef.current = currentAppId
      return
    }
    if (currentAppId && currentAppId !== prevAppIdRef.current) {
      const next = pendingStageRef.current || STAGES.checklist
      pendingStageRef.current = null
      setStageHistory([])
      setStage(next)
    } else if (!currentAppId) {
      setStage(STAGES.upload)
      setStageHistory([])
    }
    prevAppIdRef.current = currentAppId
  }, [currentAppId, stage])

  const goto = useCallback(
    (next, options = {}) => {
      const { skipHistory = false } = options
      if (next === STAGES.upload) {
        setStageHistory([])
        setStage(STAGES.upload)
        onClearApp?.()
        return
      }
      if (next === STAGES.raw) {
        setStage(STAGES.raw)
        return
      }
      if (!currentApp && next !== STAGES.upload) return
      setStage((current) => {
        if (!skipHistory && current !== next) {
          setStageHistory((history) => [...history, current])
        }
        return next
      })
    },
    [currentApp, onClearApp],
  )

  const goBack = useCallback(() => {
    setStageHistory((history) => {
      const prev = history[history.length - 1]
      if (prev != null) {
        setStage(prev)
        return history.slice(0, -1)
      }
      const fallback = {
        [STAGES.checklist]: STAGES.upload,
        [STAGES.viewer]: STAGES.checklist,
        [STAGES.consistency]: STAGES.checklist,
        [STAGES.review]: STAGES.consistency,
      }
      const target = fallback[stage]
      if (target) setStage(target)
      return history
    })
  }, [stage])

  const goForward = useCallback(() => {
    const next = {
      [STAGES.upload]: currentApp ? STAGES.checklist : null,
      [STAGES.checklist]: STAGES.consistency,
      [STAGES.viewer]: STAGES.consistency,
      [STAGES.consistency]: STAGES.review,
    }[stage]
    if (next) goto(next)
  }, [stage, currentApp, goto])

  /** Stage stepper: open a case straight at the chosen stage. "Upload" goes home exactly like the Upload hotspot did. */
  const openStage = useCallback(
    (appId, next) => {
      if (!appId || next === STAGES.upload) {
        goto(STAGES.upload)
        return
      }
      if (appId !== currentAppId) {
        pendingStageRef.current = next
        onOpenApp(appId, "Checklist")
        return
      }
      setStageHistory((history) => [...history, stage])
      setStage(next)
    },
    [currentAppId, goto, onOpenApp, stage],
  )

  const openApp = useCallback(
    (id) => {
      onOpenApp(id, "Checklist")
      setStageHistory([])
      setStage(STAGES.checklist)
    },
    [onOpenApp],
  )

  const chrome = {
    query,
    onQuery: (value) => {
      onQuery(value)
      goto(STAGES.upload, { skipHistory: true })
    },
    onHome: () => goto(STAGES.upload),
    notifications,
    onOpenNotification: openApp,
    secondaryItems,
    onNavigateSecondary,
    onLogout,
    user,
    onOpenRawOcr: () => goto(STAGES.raw, { skipHistory: true }),
  }

  return (
    <div className="co-root">
      <div className="co-body">
        {stage === STAGES.raw ? (
          <RawOcrScreen
            apps={catalog}
            currentAppId={currentAppId}
            onSelectApp={(id) => onOpenApp(id, "Checklist")}
            onBack={() => goto(STAGES.upload, { skipHistory: true })}
            chrome={chrome}
          />
        ) : null}

        {stage !== STAGES.raw && (stage === STAGES.upload || !currentApp) ? (
          <CompanyShell apps={apps} currentApp={currentApp} chrome={chrome} stage={STAGES.upload} onOpenStage={openStage}>
            <UploadScreen
              apps={apps}
              currentApp={currentApp}
              running={running}
              uploadFilter={uploadFilter}
              isAdmin={isAdmin}
              onOpen={openApp}
              onNewUploadFiles={onNewUploadFiles}
              onFilter={onFilter}
              onGoto={(target) => goto(target, { skipHistory: true })}
              chrome={chrome}
            />
          </CompanyShell>
        ) : null}

        {stage !== STAGES.raw && currentApp && stage === STAGES.checklist ? (
          <CompanyShell apps={apps} currentApp={currentApp} chrome={chrome} stage={STAGES.checklist} onOpenStage={openStage}>
            <ChecklistScreen
              app={currentApp}
              derived={derived}
              upload={upload}
              onPrevious={() => goto(STAGES.upload)}
              onOpenViewer={(index) => {
                if (index != null && derived?.view?.documents?.length) {
                  const tabs = oneTabPerType(derived.view.documents)
                  setDocIndex(viewerTabIdForSectionIndex(tabs, index, derived.view.documents))
                }
                goto(STAGES.viewer)
              }}
            />
          </CompanyShell>
        ) : null}

        {stage !== STAGES.raw && currentApp && stage === STAGES.viewer ? (
          <CompanyShell apps={apps} currentApp={currentApp} chrome={chrome} stage={STAGES.viewer} onOpenStage={openStage}>
            <ViewerScreen
              app={currentApp}
              derived={derived}
              docIndex={docIndex}
              onDocIndex={setDocIndex}
              actions={actions}
              onPrevious={() => goto(STAGES.checklist, { skipHistory: true })}
              onNext={() => goto(STAGES.consistency, { skipHistory: true })}
            />
          </CompanyShell>
        ) : null}

        {stage !== STAGES.raw && currentApp && stage === STAGES.consistency ? (
          <CompanyShell apps={apps} currentApp={currentApp} chrome={chrome} stage={STAGES.consistency} onOpenStage={openStage}>
            <ConsistencyPage
              app={currentApp}
              derived={derived}
              onPrevious={() => goto(STAGES.viewer, { skipHistory: true })}
              onNext={() => goto(STAGES.review, { skipHistory: true })}
              onOpenReview={(focus) => {
                setReviewFocus(focus || null)
                goto(STAGES.review)
              }}
            />
          </CompanyShell>
        ) : null}

        {stage !== STAGES.raw && currentApp && stage === STAGES.review ? (
          <CompanyShell apps={apps} currentApp={currentApp} chrome={chrome} stage={STAGES.review} onOpenStage={openStage}>
            <FinalReviewScreen
              app={currentApp}
              derived={derived}
              actions={actions}
              onGoto={(target) => goto(target, { skipHistory: true })}
              reviewFocus={reviewFocus}
              onClearFocus={() => setReviewFocus(null)}
              onPrevious={() => goto(STAGES.consistency, { skipHistory: true })}
            />
          </CompanyShell>
        ) : null}
      </div>

      {toast ? <div className="co-toast" role="status">{toast}</div> : null}
      <ProcessingDialog open={running} progress={progress} />
    </div>
  )
}