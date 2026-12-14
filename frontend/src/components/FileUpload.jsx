import { useRef, useState } from "react"

export default function FileUpload({ multiple = false, accept, onFiles }) {
  const inputRef = useRef(null)
  const [dragging, setDragging] = useState(false)

  function take(fileList) {
    const next = Array.from(fileList || [])
    if (next.length) onFiles(next)
  }

  return (
    <div className="flex justify-center">
      <button
        type="button"
        className={`flex w-fit flex-row items-center justify-center gap-2 rounded-lg border px-3 py-2.5 text-center transition-colors focus:outline-none focus:ring-2 focus:ring-white/30 ${
          dragging
            ? "border-[#1e9141] bg-[#1e9141]"
            : "border-[#24AA4D] bg-[#24AA4D] hover:border-[#1e9141] hover:bg-[#1e9141]"
        }`}
        onClick={() => inputRef.current?.click()}
        onDragOver={(event) => {
          event.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(event) => {
          event.preventDefault()
          setDragging(false)
          take(event.dataTransfer.files)
        }}
      >
        <span className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-white/20 text-white">
          <svg viewBox="0 0 24 24" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="1.8">
            <path d="M12 16V5M8 8l4-4 4 4" />
            <path d="M5 16v3h14v-3" />
          </svg>
        </span>
        <span className="text-xs font-bold text-white">Upload file</span>
      </button>
      <input
        ref={inputRef}
        className="hidden"
        type="file"
        accept={accept}
        multiple={multiple}
        onChange={(event) => {
          take(event.target.files)
          event.target.value = ""
        }}
      />
    </div>
  )
}
