export default function PageNav({ onPrevious, onNext }) {
  return (
    <div className="ck-pager">
      <button type="button" className="ck-nav prev" aria-label="Previous page" onClick={() => onPrevious?.()}>
        <img src="/nav-prev.png" alt="" width="48" height="48" />
      </button>
      <button type="button" className="ck-nav next" aria-label="Next page" disabled={!onNext} onClick={() => onNext?.()}>
        <img src="/nav-next.png" alt="" width="46" height="46" />
      </button>
    </div>
  )
}
