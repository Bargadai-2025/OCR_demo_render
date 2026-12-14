import { fileKind, formatFileSize, guessDocumentLabel } from "../utils/display.js"

export default function DocumentList({ files, onRemove, onOpen, previews = {}, variant = "kyc" }) {
  if (!files.length) return null

  return (
    <ul className="mt-3 divide-y divide-neutral-800 overflow-hidden rounded-lg border border-neutral-800 bg-black">
      {files.map((file, index) => {
        const preview = previews[index]
        const label = variant === "form" ? fileKind(file) : guessDocumentLabel(file.name)
        return (
          <li key={`${file.name}-${file.size}-${index}`} className="flex items-center gap-3 px-3 py-2.5">
            <button
              type="button"
              className="flex min-w-0 flex-1 items-center gap-3 text-left transition-colors hover:opacity-90"
              onClick={() => onOpen?.(index)}
            >
              <Thumb name={file.name} preview={preview} />
              <div className="min-w-0 flex-1">
                <p className="truncate text-xs font-bold text-white underline decoration-neutral-500 decoration-dotted underline-offset-2">
                  {file.name}
                </p>
                <p className="mt-0.5 text-[10px] text-white">
                  {label}
                  <span className="mx-1 text-neutral-400">·</span>
                  {formatFileSize(file.size)}
                  <span className="mx-1 text-neutral-400">·</span>
                  <span>Click to preview</span>
                </p>
              </div>
            </button>
            <button
              type="button"
              aria-label="Remove file"
              className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-lg leading-none text-neutral-400 transition-colors hover:bg-rose-950 hover:text-rose-300"
              onClick={() => onRemove(index)}
            >
              ×
            </button>
          </li>
        )
      })}
    </ul>
  )
}

function Thumb({ name, preview }) {
  if (preview) {
    return <img src={preview} alt="" className="h-8 w-8 shrink-0 rounded border border-neutral-700 object-cover" />
  }
  return (
    <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded border border-neutral-700 bg-neutral-950 text-[9px] font-bold uppercase tracking-wide text-neutral-400">
      {/\.pdf$/i.test(name) ? "PDF" : "IMG"}
    </span>
  )
}
