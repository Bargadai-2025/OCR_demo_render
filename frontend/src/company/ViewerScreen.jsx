import CompanyViewer from "./CompanyViewer.jsx"
import PageNav from "./PageNav.jsx"
import "./checklist-pages.css"

export default function ViewerScreen({ app, derived, docIndex, onDocIndex, actions, onPrevious, onNext }) {
  return (
    <section className="pv-page">
      <header className="ck-head">
        <div className="ck-title">
          <h1>Document Checklist</h1>
          <p>Verify the documents required for the company account opening.</p>
        </div>
        <PageNav onPrevious={onPrevious} onNext={onNext} />
      </header>
      <CompanyViewer
        app={app}
        derived={derived}
        docIndex={docIndex}
        onDocIndex={onDocIndex}
        onCorrect={actions?.correct}
        corrections={app?.review?.corrections}
      />
    </section>
  )
}
