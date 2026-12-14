import { useEffect, useRef, useState } from "react"

import DocumentList from "../components/DocumentList.jsx"
import DocumentPreviewModal from "../components/DocumentPreviewModal.jsx"
import DocumentViewer from "../components/DocumentViewer.jsx"
import DocumentExtractsView from "../components/DocumentExtractsView.jsx"
import ExtractResultView from "../components/ExtractResultView.jsx"
import StructuredOnboardingView from "../components/StructuredOnboardingView.jsx"
import FileUpload from "../components/FileUpload.jsx"
import KycScanner from "../components/KycScanner.jsx"
import bargadLogo from "../../powered_by_bargad_logo.svg"
import { extractImage, fetchHealth, verifyDocuments } from "../services/api.js"
import { downloadComparisonXlsx } from "../utils/exportComparison.js"
import { buildPreviewPages, countPdfPages } from "../utils/preview.js"
import { sourceTabLabel } from "../utils/display.js"
 
const UPLOAD_ACCEPT =
  ".pdf,.jpg,.jpeg,.png,.webp,application/pdf,image/jpeg,image/png,image/webp"
const IMAGE_FILE_RE = /\.(jpe?g|png|webp)$/i

export default function Verification() {
  const [uploadFile, setUploadFile] = useState(null)
  const [scans, setScans] = useState([])
  const [running, setRunning] = useState(false)
  const [error, setError] = useState("")
  const [result, setResult] = useState(null)
  const [extractResult, setExtractResult] = useState(null)
  const [health, setHealth] = useState(null)
  const [localUrl, setLocalUrl] = useState("")
  const [preview, setPreview] = useState(null)
  const [resultsTab, setResultsTab] = useState(1)
  const [scanPhase, setScanPhase] = useState("classify")
  const abortRef = useRef(null)
  const resultsPanelRef = useRef(null)

  const uploadIsImage = Boolean(uploadFile && IMAGE_FILE_RE.test(uploadFile.name))
  const canProcess = Boolean(uploadFile) && !running

  useEffect(() => {
    let active = true
    fetchHealth()
      .then((payload) => {
        if (active) setHealth(payload)
      })
      .catch(() => {
        if (active) setHealth({ ok: false, ready: false, error: "The verification service is not reachable." })
      })
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    if (!result) return
    resultsPanelRef.current?.scrollIntoView({ behavior: "smooth", block: "start" })
  }, [resultsTab, result])

  useEffect(() => {
    if (!uploadFile) {
      setLocalUrl("")
      return undefined
    }
    const url = URL.createObjectURL(uploadFile)
    setLocalUrl(url)
    return () => URL.revokeObjectURL(url)
  }, [uploadFile])

  async function openUploadPreview() {
    if (!uploadFile) return
    if (uploadIsImage) {
      const pages = buildPreviewPages({ file: uploadFile, localUrl, documents: [] })
      setPreview({
        title: "Uploaded image",
        filename: uploadFile.name,
        pages,
      })
      return
    }
    let pages = buildPreviewPages({
      file: uploadFile,
      localUrl,
      documents: [result?.form, ...(result?.kyc_documents || [])].filter(Boolean),
    })
    if (pages.length === 1 && pages[0].isPdf) {
      const count = countPdfPages(await uploadFile.arrayBuffer())
      if (count > 1) {
        pages = Array.from({ length: count }, (_, index) => ({
          page: index + 1,
          url: `${localUrl}#page=${index + 1}`,
          isPdf: true,
        }))
      }
    }
    setPreview({
      title: "Uploaded PDF",
      filename: uploadFile.name,
      pages,
    })
  }

  function clearResults() {
    setResult(null)
    setExtractResult(null)
    setScans([])
    setResultsTab(1)
    setScanPhase("classify")
  }
  

  function onStop() {
    abortRef.current?.abort()
  } 

  function onDownloadTable() {
    if (!result || resultsTab !== 1) return
    const tab1 = true
    const rows = result.comparison || []
    let kycColumns = result.comparison_kyc_columns || []
    if (!kycColumns.length && tab1 && result.kyc_documents?.length) {
      kycColumns = result.kyc_documents.map((document, index) => ({
        source: document.document_type || `kyc-${index}`,
        label: sourceTabLabel(document.document_type) || `KYC ${index + 1}`,
      }))
    }
    const base = uploadFile?.name?.replace(/\.[^.]+$/i, "") || "verification"
    downloadComparisonXlsx({
      rows,
      kycColumns,
      filename: `${base}-${tab1 ? "form-vs-kyc" : "ocr-output"}.xlsx`,
      sheetName: tab1 ? "Form vs KYC" : "OCR output",
    })
  }

  async function onProcess() {
    const controller = new AbortController()
    abortRef.current = controller
    setError("")
    clearResults()
    setRunning(true)
    try {
      if (uploadIsImage) {
        const payload = await extractImage(uploadFile, controller.signal)
        setExtractResult(payload)
      } else {
        const payload = await verifyDocuments(
          uploadFile,
          [],
          (event) => {
            if (event.event === "packet_phase") {
              setScanPhase(event.phase === "extract" ? "extract" : "classify")
            } else if (event.event === "packet_inventory") {
              setScans(buildInventoryScans(event.checklist || []))
              if (event.phase === "extract") setScanPhase("extract")
            } else if (event.event === "scan_detect") {
              setScans((current) => applyScanDetect(current, event))
            } else if (event.event === "document") {
              setScans((current) => applyScanEvent(current, event))
            }
          },
          controller.signal,
        )
        setResult(payload)
        if (payload.packet_scan?.checklist?.length) {
          setScans(mergeFinalScans(payload.packet_scan.checklist))
        } else {
          setScans((current) => current.map((item) => ({ ...item, done: true })))
        }
      }
    } catch (caught) {
      if (caught?.name === "AbortError") {
        setError(uploadIsImage ? "Extraction stopped." : "Verification stopped.")
      } else {
        setError(caught.message || (uploadIsImage ? "Extraction failed." : "Verification failed."))
      }
    } finally {
      if (abortRef.current === controller) abortRef.current = null
      setRunning(false)
    }
  }

  const processLabel = running
    ? uploadIsImage
      ? "Extracting…"
      : "Verifying…"
    : "Verify Documents"

  return (
    <div className="relative min-h-screen bg-black pb-16 text-white">
      <header className="bg-[#24AA4D] text-white">
        <div className="mx-auto w-full max-w-[1600px] px-6 py-4">
          <h1 className="text-2xl font-bold tracking-wide">Customer Document Verification</h1>
          <p className="mt-0.5 text-sm text-white/90">KYC & customer information verification</p>
        </div>
      </header>

      <main className="mx-auto flex w-full max-w-[1600px] flex-col gap-6 px-6 py-6">
        {health && health.ready === false ? (
          <p className="border border-rose-500/70 bg-rose-950/80 px-4 py-3 text-sm text-rose-100">
            {health.error || "The vision model is not ready."}
          </p>
        ) : null}

        <section className="rounded-lg border border-neutral-800 bg-neutral-950 p-4">
          <div className="mb-3 border-l-2 border-[#24AA4D] pl-2.5">
            <h3 className="text-sm font-bold text-white">Upload document</h3>
          </div>
          <FileUpload
            accept={UPLOAD_ACCEPT}
            onFiles={(files) => {
              const file = files[0]
              if (!file) return
              if (!isAllowedUpload(file.name)) {
                setError("Use a PDF or an image (JPEG, PNG, WebP).")
                return
              }
              setError("")
              clearResults()
              setUploadFile(file)
            }}
          />
          <DocumentList
            variant="form"
            files={uploadFile ? [uploadFile] : []}
            onOpen={() => openUploadPreview()}
            onRemove={() => {
              setUploadFile(null)
              clearResults()
            }}
          />
        </section>

        <div className="flex justify-center gap-3">
          <button
            type="button"
            disabled={!canProcess}
            className="rounded-lg bg-[#24AA4D] px-5 py-2.5 text-sm font-bold text-white transition-colors hover:bg-[#1e9141] focus:outline-none focus:ring-2 focus:ring-[#24AA4D]/50 disabled:cursor-not-allowed disabled:bg-neutral-800 disabled:text-neutral-500"
            onClick={onProcess}
          >
            {processLabel}
          </button>
          {running ? (
            <button
              type="button"
              className="rounded-lg border border-rose-500 px-5 py-2.5 text-sm font-bold text-rose-300 transition-colors hover:bg-rose-950 focus:outline-none focus:ring-2 focus:ring-rose-500/50"
              onClick={onStop}
            >
              Stop
            </button>
          ) : null}
        </div>

        {!uploadIsImage && (running || scans.length > 0) ? (
          <KycScanner items={scans} active={running} phase={scanPhase} />
        ) : null}

        {result ? (
          <div className="flex flex-wrap items-center justify-center gap-2">
            <ResultsTabPill active={resultsTab === 1} onClick={() => setResultsTab(1)}>
              Tab 1 — Form vs KYC
            </ResultsTabPill>
            <ResultsTabPill active={resultsTab === 2} onClick={() => setResultsTab(2)}>
              Tab 2 — Document extracts
            </ResultsTabPill>
            <ResultsTabPill active={resultsTab === 3} onClick={() => setResultsTab(3)}>
              Tab 3 — Entity / directors
            </ResultsTabPill>
            <button
              type="button"
              aria-label="Download Tab 1 table as Excel"
              title="Download Tab 1 — Form vs KYC (.xlsx)"
              disabled={resultsTab !== 1}
              className="inline-flex h-9 w-9 items-center justify-center rounded-full border border-neutral-700 bg-neutral-950 text-white transition-colors hover:border-[#24AA4D] hover:text-[#24AA4D]"
              onClick={onDownloadTable}
            >
              <DownloadIcon />
            </button>
          </div>
        ) : null}

        {error ? <p className="border border-rose-500/70 bg-rose-950/80 px-4 py-3 text-sm text-rose-100">{error}</p> : null}

        <div ref={resultsPanelRef} className="scroll-mt-4">
          {result && resultsTab === 1 ? (
            <DocumentViewer
              kycDocuments={result.kyc_documents}
              comparison={result.comparison || []}
              comparisonKycColumns={result.comparison_kyc_columns || []}
            />
          ) : null}

          {result && resultsTab === 2 ? <DocumentExtractsView result={result} /> : null}

          {result && resultsTab === 3 ? (
            <StructuredOnboardingView
              data={result.validation_view || result.structured_onboarding}
              raw={result.structured_onboarding}
            />
          ) : null}
        </div>

        {extractResult ? (
          <ExtractResultView
            documentType={extractResult.document_type}
            fields={extractResult.fields}
            filename={uploadFile?.name}
          />
        ) : null}
      </main>

      <DocumentPreviewModal
        open={Boolean(preview)}
        title={preview?.title}
        filename={preview?.filename}
        pages={preview?.pages}
        onClose={() => {
          setPreview((current) => {
            if (current?.revokeUrl) URL.revokeObjectURL(current.revokeUrl)
            return null
          })
        }}
      />

      <img src={bargadLogo} alt="Powered by Bargad" className="pointer-events-none absolute right-4 bottom-4 h-6 w-auto" />
    </div>
  )
}

function isAllowedUpload(name) {
  return /\.(pdf|jpe?g|png|webp)$/i.test(name)
}

function applyScanDetect(items, event) {
  const key = event.key
  if (!key) return items
  if (items.some((item) => item.key === key)) {
    return items.map((item) =>
      item.key === key
        ? {
            ...item,
            found: true,
            name: event.label || item.name,
            pages: Array.from(new Set([...(item.pages || []), event.page].filter(Boolean))),
          }
        : item,
    )
  }
  return [
    ...items,
    {
      index: items.length,
      key,
      name: event.label || key,
      found: true,
      done: false,
      pages: event.page ? [event.page] : [],
    },
  ]
}

function buildInventoryScans(checklist) {
  return checklist.map((item, index) => ({
    index,
    key: item.key,
    name: item.label,
    found: Boolean(item.found),
    done: false,
    pages: item.page_numbers || [],
  }))
}

function mergeFinalScans(checklist) {
  return checklist.map((item, index) => ({
    index,
    key: item.key,
    name: item.label,
    found: Boolean(item.found),
    done: Boolean(item.extracted),
    pages: item.page_numbers || [],
  }))
}

function applyScanEvent(items, event) {
  if (event.role === "form") {
    return items.map((item) =>
      item.key === "onboarding_form"
        ? {
            ...item,
            done: item.done || event.step === "extracted",
            found: true,
            name: item.name || "Onboarding form",
          }
        : item,
    )
  }
  if (event.role !== "kyc") return items

  const key = event.key
  const index = event.index
  const name = event.filename || "Attachment"
  const found = event.step === "identified" || event.step === "ocr" || event.step === "extracted"
  const done = event.step === "extracted"

  if (key && items.some((item) => item.key === key)) {
    return items.map((item) =>
      item.key === key
        ? {
            ...item,
            name: name || item.name,
            found: item.found || found,
            done: item.done || done,
            pages: event.page_numbers?.length ? event.page_numbers : item.pages,
          }
        : item,
    )
  }

  const existing = items.find((item) => item.index === index)
  if (!existing) {
    return [
      ...items,
      {
        index,
        key: key || `kyc-${index}`,
        name,
        found,
        done,
        pages: event.page_numbers || [],
      },
    ]
  }
  return items.map((item) =>
    item.index === index
      ? {
          ...item,
          key: key || item.key,
          name,
          found: item.found || found,
          done: item.done || done,
          pages: event.page_numbers?.length ? event.page_numbers : item.pages,
        }
      : item,
  )
}

function DownloadIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path
        d="M12 3v12m0 0l4-4m-4 4l-4-4M5 21h14"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

function ResultsTabPill({ active, onClick, children }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`rounded-full px-4 py-2 text-xs font-bold transition-colors ${
        active
          ? "bg-[#24AA4D] text-white"
          : "border border-neutral-700 bg-neutral-950 text-neutral-300 hover:border-[#24AA4D] hover:text-white"
      }`}
    >
      {children}
    </button>
  )
}
