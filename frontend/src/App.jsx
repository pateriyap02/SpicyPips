import DismissibleNotice from './DismissibleNotice.jsx'
import AsyncSection from './AsyncSection.jsx'
import { isKiteLoginRedirect } from './kiteLoginRedirect.js'
import { lazy, useEffect, useState } from 'react'
import BrandLogo from './BrandLogo.jsx'
import Terminal from './Terminal.jsx'
import AdminPortal from './AdminPortal.jsx'
import AboutPage from './AboutPage.jsx'
import { useAppTheme } from './theme.js'
import { AboutLink, CoffeeLink, SitePageHeader, ThemeToggle } from './AboutLink.jsx'
import { readApiJson } from './apiResponse.js'
const UserPortal = lazy(() => import('./UserPortal.jsx'))

function Icon({ name, size = 20, ...props }) {
  const paths = {
    arrow: <path d="M5 12h14m-6-6 6 6-6 6" />,
    external: <><path d="M14 4h6v6m0-6-10 10" /><path d="M20 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1h5" /></>,
    lock: <><rect x="5" y="10" width="14" height="11" rx="2" /><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 5v2" /></>,
    check: <path d="m5 12 4 4L19 6" />,
    refresh: <><path d="M20 7v5h-5M4 17v-5h5" /><path d="M6 6a8 8 0 0 1 13 3M5 15a8 8 0 0 0 13 3" /></>,
    shield: <><path d="m12 3 8 3v6c0 5-8 9-8 9s-8-4-8-9V6l8-3Z" /><path d="m8 12 3 3 5-6" /></>,
  }
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...props}>{paths[name]}</svg>
}

const signedOut = { connected: false, state: 'signed_out', has_saved_session: false }

async function apiRequest(path, options = {}) {
  let response
  try {
    response = await fetch(path, { ...options, cache: 'no-store' })
  } catch (error) {
    if (error.name === 'AbortError') throw error
    throw new Error('Cannot reach the local login service. Make sure the app is running, then try again.')
  }
  let data
  try { data = await response.json() } catch {
    throw new Error('The local login service is unavailable. Please try again.')
  }
  if (!response.ok) {
    throw new Error(typeof data.detail === 'string' ? data.detail : 'Please check your login details and try again.')
  }
  // Keep only public status fields in React. No broker token is requested.
  return { connected: data.connected, state: data.state, has_saved_session: data.has_saved_session,
    display_name: data.display_name, expires_at: data.expires_at, message: data.message }
}

function expiryLabel(value) {
  if (!value || !Number.isFinite(new Date(value).getTime())) return 'Until Kite ends the session'
  return new Intl.DateTimeFormat('en-IN', {
    day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Kolkata', timeZoneName: 'short',
  }).format(new Date(value))
}

export function KitePortal({ navigate = (url) => window.location.assign(url), administration = false, onSignOut }) {
  const theme = useAppTheme()
  const [session, setSession] = useState(signedOut)
  const [checking, setChecking] = useState(true)
  const [submitting, setSubmitting] = useState(false)
  const [changingAccount, setChangingAccount] = useState(false)
  const [error, setError] = useState('')
  const [apiKey, setApiKey] = useState('')
  const [apiSecret, setApiSecret] = useState('')
  const [requestToken, setRequestToken] = useState('')
  const [manualLogin, setManualLogin] = useState(false)

  useEffect(() => {
    const outcome = new URLSearchParams(window.location.search).get('kite_login')
    const messages = {
      expired: 'This sign-in attempt expired. Enter your API key and secret to start again.',
      invalid_state: 'This return could not be matched to your browser. Start the Kite login again from this page.',
      cancelled: 'Kite sign-in was not completed. Please try again.',
      rejected: 'Kite could not complete this login. Check your app credentials and start again.',
      unavailable: 'Kite is temporarily unavailable. Please start a fresh login shortly.',
    }
    if (outcome) {
      if (messages[outcome]) { setError(messages[outcome]); setChangingAccount(true) }
      window.history.replaceState(null, '', window.location.pathname)
    }
  }, [])

  useEffect(() => {
    document.title = administration ? 'Administration · Spicy Pips' : 'Market terminal · Spicy Pips'
  }, [session.connected, changingAccount, administration])

  useEffect(() => {
    const controller = new AbortController()
    apiRequest('/api/auth/status', { signal: controller.signal })
      .then(setSession)
      .catch((err) => { if (err.name !== 'AbortError') setError(err.message) })
      .finally(() => { if (!controller.signal.aborted) setChecking(false) })
    return () => controller.abort()
  }, [])

  async function checkConnection() {
    setChecking(true)
    setError('')
    try { setSession(await apiRequest('/api/auth/status')) }
    catch (err) { setError(err.message) }
    finally { setChecking(false) }
  }

  async function login(event) {
    event.preventDefault()
    if (submitting) return
    setSubmitting(true)
    setError('')
    try {
      if (!manualLogin) {
        const response = await fetch('/api/auth/start', {
          method: 'POST', cache: 'no-store', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ api_key: apiKey.trim(), api_secret: apiSecret.trim() }),
        })
        const data = await readApiJson(response)
        if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Check your API key and secret, then try again.')
        if (!isKiteLoginRedirect(data.authorization_url, data.callback_url)) throw new Error('The login service returned an invalid redirect.')
        setApiSecret(''); setRequestToken('')
        navigate(data.authorization_url)
        return
      }
      const status = await apiRequest('/api/auth/login', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ api_key: apiKey.trim(), api_secret: apiSecret.trim(), request_token: requestToken.trim() }),
      })
      setApiKey('')
      setApiSecret('')
      setRequestToken('')
      setSession(status)
      setChangingAccount(false)
    } catch (err) { setError(err.message) }
    finally { setSubmitting(false) }
  }

  const validKey = /^[a-zA-Z0-9]+$/.test(apiKey.trim())
  const kiteLoginUrl = `https://kite.zerodha.com/connect/login?v=3&api_key=${encodeURIComponent(apiKey.trim())}`
  const showForm = !session.connected || changingAccount
  const statusText = checking ? 'Checking connection' : session.connected ? 'Connected' : session.state === 'unavailable' ? 'Check connection' : 'Not connected'

  if (session.connected && !changingAccount && !administration) {
    return <Terminal session={session} onConnection={() => { if (onSignOut) navigate('/admin'); else { setChangingAccount(true); checkConnection() } }} onSignOut={onSignOut} />
  }

  return (
    <div className="app-shell" data-theme={theme}>
      <header className="topbar">
        <a className="brand" href="/" aria-label="Spicy Pips home">
          <BrandLogo /><span className="brand-divider" /> <span className="breadcrumb">Administration</span>
        </a>
        <div className="portal-header-actions">{administration && <a href="/">User sign in with Google</a>}<a href="/terminal">Market terminal</a>{onSignOut && <button className="text-button portal-signout" onClick={onSignOut}>Sign out</button>}<span className="local-badge"><span className="local-dot" />Owner access</span><ThemeToggle /><AboutLink /><CoffeeLink /></div>
      </header>

      <main className="connection-layout">
        <section className="intro" aria-labelledby="page-title">
          <span className="eyebrow">PRIVATE ADMINISTRATION</span>
          <h1 id="page-title">Your administrative<br /><span>terminal.</span></h1>
          <p className="intro-copy">Manage the Kite connection that powers Spicy Pips.<br className="desktop-break" /> Your market terminal stays connected to this workspace.</p>
          <ol className="steps">
            <li><span className="step-number">01</span><div><strong>Manage your market connection</strong><p>Use the API key and secret from your Kite app.</p></div></li>
            <li><span className="step-number">02</span><div><strong>Sign in with Zerodha</strong><p>Complete Kite’s sign-in and verification in the browser.</p></div></li>
            <li><span className="step-number">03</span><div><strong>Power the market terminal</strong><p>We capture the token automatically and save your session.</p></div></li>
          </ol>
          <div className="privacy-note"><Icon name="shield" size={23} /><p><strong>Your broker session stays on the server.</strong><br />Only your administrator account can manage it.</p></div>
        </section>

        <section className="login-card" aria-labelledby="card-title">
          <div className="card-topline"><span className="kite-mark" aria-hidden="true"><svg width="30" height="30" viewBox="0 0 32 32" fill="none"><path d="M4 9 19 4l9 10-16 14-1-12-7-7Z" fill="currentColor" /><path d="m11 16 17-2" stroke="white" strokeWidth="1.6" /></svg></span><span className={`connection-badge ${session.connected ? 'is-connected' : ''}`}><span />{statusText}</span></div>
          <h2 id="card-title">Kite Connect</h2>
          <p className="card-description">{session.connected && !changingAccount ? 'Your account is connected to Spicy Pips.' : 'Enter your app details to connect securely.'}</p>

          {error && <DismissibleNotice><div className="notice error-notice" role="alert">{error}<button type="button" className="text-button retry-button" onClick={checkConnection} disabled={checking || submitting}>Try again</button></div></DismissibleNotice>}

          {checking ? <div className="checking-state" role="status"><span className="spinner" />Checking your saved login…</div> :
            session.connected && !changingAccount ? (
              <div className="connected-panel" role="status">
                <span className="success-icon"><Icon name="check" size={28} /></span>
                <h3>You’re connected</h3>
                <p className="account-name">{session.display_name || 'Kite account'}</p>
                <div className="session-detail"><span>Session available until</span><strong>{expiryLabel(session.expires_at)}</strong></div>
                <p className="connected-copy">Your login is saved. Refresh this page or restart the app and pick up where you left off.</p>
                <a className="primary-button portal-link-button" href="/terminal">Open market terminal<Icon name="arrow" size={18} /></a><button className="text-button switch-account" type="button" onClick={checkConnection}>Check connection</button>
                <button type="button" className="text-button switch-account" onClick={() => { setChangingAccount(true); setError('') }}>Replace Kite connection</button>
              </div>
            ) : session.state === 'unavailable' && !changingAccount ? (
              <div className="unavailable-panel"><Icon name="refresh" size={30} /><h3>Your login is saved</h3><p>{session.message}</p><button className="primary-button" type="button" onClick={checkConnection}>Check again</button><button className="text-button switch-account" onClick={() => setChangingAccount(true)}>Use new credentials</button></div>
            ) : showForm && (
              <form onSubmit={login} aria-label="Kite login">
                {session.state === 'expired' && <DismissibleNotice><div className="notice" role="status">{session.message}</div></DismissibleNotice>}
                {changingAccount && session.connected && <DismissibleNotice><div className="notice" role="status">Your current connection stays active until the new login succeeds.</div></DismissibleNotice>}
                <div className="field-group"><label htmlFor="api-key">API Key</label><input id="api-key" name="api_key" type="text" autoComplete="off" autoCapitalize="none" spellCheck={false} maxLength={128} required value={apiKey} onChange={(e) => setApiKey(e.target.value)} placeholder="Enter your API key" disabled={submitting} /></div>
                <div className="field-group"><label htmlFor="api-secret">API Secret</label><div className="input-with-icon"><input id="api-secret" name="api_secret" type="password" autoComplete="off" maxLength={128} required value={apiSecret} onChange={(e) => setApiSecret(e.target.value)} placeholder="Enter your API secret" disabled={submitting} /><Icon name="lock" size={17} /></div></div>
                {!manualLogin && <div className="automatic-login-note"><Icon name="shield" size={18} /><p>You’ll continue to Zerodha to sign in. Spicy Pips captures the request token automatically and brings you back here.</p></div>}
                {manualLogin && <div className="field-group token-field"><div className="field-label-row"><label htmlFor="request-token">Request Token</label>{validKey ? <a href={kiteLoginUrl} target="_blank" rel="noopener noreferrer" className="kite-login-link">Open Kite login<Icon name="external" size={13} /></a> : <span className="inactive-link" title="Enter an API key to open Kite login">Open Kite login<Icon name="external" size={13} /></span>}</div><input id="request-token" name="request_token" type="password" autoComplete="off" spellCheck={false} maxLength={2048} required value={requestToken} onChange={(e) => setRequestToken(e.target.value)} placeholder="Paste your request token" aria-describedby="token-help" disabled={submitting} /><p id="token-help" className="field-help">Use the token from Kite’s redirect URL. You can also paste the full redirect URL.</p></div>}
                <button className="primary-button" type="submit" disabled={submitting}>{submitting ? <><span className="spinner" />Connecting…</> : <>Login<Icon name="arrow" size={18} /></>}</button>
                <button className="text-button switch-account" type="button" disabled={submitting} onClick={() => { setManualLogin((current) => !current); setRequestToken(''); setError('') }}>{manualLogin ? 'Use automatic Kite login' : 'Enter a request token manually instead'}</button>
                {!manualLogin && <details className="callback-setup"><summary>One-time Kite app setup</summary><p>Set your app’s Redirect URL in the Kite developer console to:</p><code>{['127.0.0.1', 'localhost'].includes(window.location.hostname) ? 'http://127.0.0.1:8000/api/auth/callback' : `${window.location.origin}/api/auth/callback`}</code></details>}
                {changingAccount && session.connected && <button className="text-button switch-account" type="button" disabled={submitting} onClick={() => { setChangingAccount(false); setError('') }}>Back to saved connection</button>}
              </form>
            )}

          <div className="card-footer"><Icon name="lock" size={14} /><span>Your access token is never sent to this browser.</span></div>
        </section>
      </main>
      <footer className="page-footer"><span>Spicy Pips <span className="footer-dot">·</span> KITE CONNECT</span><p>Kite sessions expire at 6:00 AM IST. Log in again when your session ends.</p></footer>
    </div>
  )
}

export default function App(props) {
  const theme = useAppTheme()
  if (window.location.pathname === '/about') return <AboutPage />
  if (window.location.pathname === '/admin' || window.location.pathname === '/terminal') {
    return <AdminPortal>{(onSignOut) => <KitePortal {...props} administration={window.location.pathname === '/admin'} onSignOut={onSignOut} />}</AdminPortal>
  }
  return <AsyncSection label="sign in" fallback={<div className="app-shell portal-status-shell" data-theme={theme}><SitePageHeader /><div className="portal-loading portal-status-content" role="status">Loading Spicy Pips…</div></div>}><UserPortal /></AsyncSection>
}
