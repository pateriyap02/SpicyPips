import DismissibleNotice from './DismissibleNotice.jsx'
import { useEffect, useRef, useState } from 'react'
import BrandLogo from './BrandLogo.jsx'
import { useAppTheme } from './theme.js'
import SiteHeaderActions from './AboutLink.jsx'

const waiting = {
  available: false,
  message: 'The administrator must sign in with the API key and secret and connect Kite before users can enter the terminal.',
}

export default function UserTerminalGate({ children }) {
  const theme = useAppTheme()
  const [status, setStatus] = useState(null)
  const [checking, setChecking] = useState(true)
  const [error, setError] = useState('')
  const refresh = useRef(null)
  const revision = useRef(0)

  useEffect(() => {
    let active = true
    const controller = new AbortController()
    async function check() {
      const requestRevision = ++revision.current
      setChecking(true)
      try {
        const response = await fetch('/api/user/availability', { cache: 'no-store', signal: controller.signal })
        if (!response.ok) throw new Error('The administrator connection could not be verified. Please check again.')
        const result = await response.json()
        if (active && requestRevision === revision.current) {
          setStatus(result.available === true ? result : { ...waiting, ...result, available: false })
          setError('')
        }
      } catch (err) {
        if (active && err.name !== 'AbortError' && requestRevision === revision.current) {
          setStatus(waiting); setError('Cannot verify the administrator connection. Please try again shortly.')
        }
      } finally { if (active && requestRevision === revision.current) setChecking(false) }
    }
    function closed(event) {
      revision.current += 1
      setStatus({ ...waiting, message: event.detail?.detail || waiting.message })
      setChecking(false)
    }
    refresh.current = check
    check()
    const interval = setInterval(check, 5000)
    window.addEventListener('focus', check)
    window.addEventListener('myalgo:market-closed', closed)
    return () => { active = false; controller.abort(); clearInterval(interval); window.removeEventListener('focus', check); window.removeEventListener('myalgo:market-closed', closed); refresh.current = null }
  }, [])

  useEffect(() => { if (!status?.available) document.title = 'Waiting for administrator · Spicy Pips' }, [status?.available])

  if (status?.available) return children
  return <div className="app-shell" data-theme={theme}>
    <header className="topbar"><a className="brand" href="/" aria-label="Spicy Pips home"><BrandLogo /></a><SiteHeaderActions><span className="local-badge">Administrator connection required</span></SiteHeaderActions></header>
    <main className="connection-layout">
      <section className="intro"><span className="eyebrow">MARKET TERMINAL ACCESS</span><h1>Administrator first.<br /><span>Then your workspace.</span></h1><p className="intro-copy">The administrator connects the market engine before user sign-in becomes available.</p><ol className="steps"><li><span className="step-number">01</span><div><strong>Administrator signs in</strong><p>The owner enters the configured API key and secret.</p></div></li><li><span className="step-number">02</span><div><strong>Kite connection is verified</strong><p>The administrator completes Zerodha sign-in if a new session is needed.</p></div></li><li><span className="step-number">03</span><div><strong>Users open their own terminals</strong><p>Sign in with your personal account when the market connection is ready.</p></div></li></ol></section>
      <section className="login-card owner-card" aria-labelledby="gate-title"><div className="card-topline"><span className="owner-lock" aria-hidden="true">⌘</span><span className="connection-badge">WAITING FOR ADMINISTRATOR</span></div><h2 id="gate-title">Terminal access is paused</h2><p className="card-description">Your account and saved data remain private while the administrator reconnects.</p>
        <DismissibleNotice><div className="notice" role="status">{status?.message || waiting.message}</div></DismissibleNotice>
        {error && <DismissibleNotice><div className="notice error-notice" role="alert">{error}</div></DismissibleNotice>}
        <div className="gate-explanation"><strong>Why am I blocked?</strong><p>User sign-in stays paused while the administrator is signed out or the Kite connection is unavailable. It returns automatically after the administrator reconnects.</p></div>
        <button className="primary-button" onClick={() => refresh.current?.()} disabled={checking}>{checking ? 'Checking connection…' : 'Check again'}</button>
        <a className="text-button portal-admin-entry gate-admin-link" href="/admin">Administrator sign in →</a>
        <p className="field-help">This page checks automatically. User sign-in appears once the administrator connection is ready.</p><div className="card-footer">Administrator access and user accounts stay separate.</div>
      </section>
    </main><footer className="page-footer"><span>Spicy Pips · MARKET TERMINAL</span><span>User sign-in follows the administrator connection.</span></footer>
  </div>
}
