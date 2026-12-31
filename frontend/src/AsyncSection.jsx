import { Component, Suspense } from 'react'
import DismissibleNotice from './DismissibleNotice.jsx'

class SectionErrorBoundary extends Component {
  state = { failed: false }
  static getDerivedStateFromError() { return { failed: true } }
  render() {
    if (!this.state.failed) return this.props.children
    return <section className="history-panel t-empty">
      <DismissibleNotice><p role="alert">This section could not be loaded. Reload the page to get the latest website files.</p></DismissibleNotice>
      <button type="button" className="t-button" onClick={() => window.location.reload()}>Reload page</button>
    </section>
  }
}

export default function AsyncSection({ children, label, fallback }) {
  return <SectionErrorBoundary><Suspense fallback={fallback || <div className="history-panel t-empty" role="status"><span className="spinner" />Loading {label}…</div>}>{children}</Suspense></SectionErrorBoundary>
}
