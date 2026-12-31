import DismissibleNotice from './DismissibleNotice.jsx'
import { isKiteLoginRedirect } from './kiteLoginRedirect.js'
import { useEffect, useState } from 'react'
import BrandLogo from './BrandLogo.jsx'
import { useAppTheme } from './theme.js'
import SiteHeaderActions from './AboutLink.jsx'
import { readApiJson } from './apiResponse.js'

export default function AdminPortal({ children, navigate = (url) => window.location.assign(url) }) {
  const theme = useAppTheme()
  const [session, setSession] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [apiKey, setApiKey] = useState('')
  const [apiSecret, setApiSecret] = useState('')
  const [loginMode, setLoginMode] = useState(null)
  const kiteLogin = (loginMode || (session?.kite_login_available ? 'kite' : 'password')) === 'kite'
  const setup = session?.setup_available && !session?.configured

  async function readSession(signal) {
    const response = await fetch('/api/admin/session', { cache: 'no-store', signal })
    if (!response.ok) throw new Error('Cannot check administrator access. Please try again.')
    const result = await readApiJson(response)
    setSession(result)
    return result
  }

  useEffect(() => {
    if (window.location.hostname === 'localhost' && window.location.port === '5173') {
      window.location.replace(`http://127.0.0.1:5173${window.location.pathname}${window.location.search}${window.location.hash}`)
      return
    }
    document.title = 'Administrator access · Spicy Pips'
    const controller = new AbortController()
    readSession(controller.signal).catch((err) => { if (err.name !== 'AbortError') setError('Cannot reach Spicy Pips. Check that the app is running and try again.') })
    const check = () => readSession(controller.signal).catch(() => {})
    window.addEventListener('focus', check)
    window.addEventListener('myalgo:admin-expired', check)
    const timer = setInterval(check, 60000)
    return () => { controller.abort(); clearInterval(timer); window.removeEventListener('focus', check); window.removeEventListener('myalgo:admin-expired', check) }
  }, [])

  async function submit(event) {
    event.preventDefault()
    if (!kiteLogin && setup && password !== confirm) { setError('The passwords do not match.'); return }
    setBusy(true); setError('')
    try {
      const response = await fetch(`/api/admin/${kiteLogin ? 'kite-login' : setup ? 'setup' : 'login'}`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(kiteLogin ? { api_key: apiKey.trim(), api_secret: apiSecret.trim() } : { email, password }), cache: 'no-store',
      })
      const result = await readApiJson(response)
      if (!response.ok) throw new Error(result.detail || 'Sign-in could not be completed.')
      setPassword(''); setConfirm(''); setEmail(''); setApiKey(''); setApiSecret('')
      if (result.authorization_url) {
        if (!isKiteLoginRedirect(result.authorization_url, result.callback_url)) throw new Error('The login service returned an invalid redirect. Please retry.')
        navigate(result.authorization_url)
        return
      }
      setSession((current) => ({ ...current, ...result }))
    } catch (err) { setError(err.message) }
    finally { setBusy(false) }
  }

  async function signOut() {
    setError('')
    try {
      const response = await fetch('/api/admin/logout', { method: 'POST' })
      if (!response.ok) throw new Error('Sign-out could not be completed. Please try again.')
      setSession((current) => ({ ...current, authenticated: false, identity: null }))
    } catch (err) { setError(err.message) }
  }

  if (session?.authenticated) return <>{error && <DismissibleNotice><div className="notice error-notice portal-global-error" role="alert">{error}</div></DismissibleNotice>}{children(signOut)}</>

  return <div className="app-shell" data-theme={theme}>
    <header className="topbar"><a className="brand" href="/" aria-label="Spicy Pips home"><BrandLogo /><span className="brand-divider" /><span className="breadcrumb">Administration</span></a><SiteHeaderActions><span className="local-badge">Owner access only</span></SiteHeaderActions></header>
    <main className="connection-layout admin-access-layout">
      <section className="intro"><span className="eyebrow">PRIVATE ADMINISTRATION</span><h1>One owner.<br /><span>Your controls.</span></h1><p className="intro-copy">Manage your Kite connection and market engine from one private workspace.</p><ol className="steps"><li><span className="step-number">01</span><div><strong>Administrator access</strong><p>Your account is the only administrator.</p></div></li><li><span className="step-number">02</span><div><strong>Connected market terminal</strong><p>Manage the connection, scans, and historical analysis.</p></div></li><li><span className="step-number">03</span><div><strong>A separate space for users</strong><p>User accounts have their own watchlists and saved reports.</p></div></li></ol></section>
      <section className="login-card owner-card"><div className="card-topline"><span className="owner-lock" aria-hidden="true">⌘</span><span className="connection-badge">ADMINISTRATOR</span></div>
        <h2>{kiteLogin ? 'Administrator Kite login' : setup ? 'Create your owner account' : 'Administrator sign in'}</h2>
        <p className="card-description">{kiteLogin ? 'Enter your administrator API key and secret to open Spicy Pips. We’ll reuse your saved Kite connection or continue to Zerodha if a new session is needed.' : setup ? 'Set your private administrator email and password. This setup is available once on your local app.' : 'Sign in to open the administrative terminal.'}</p>
        {error && <DismissibleNotice><div className="notice error-notice" role="alert">{error}</div></DismissibleNotice>}
        {!session ? <div className="checking-state" role="status">{error ? <button className="text-button" onClick={() => { setError(''); readSession().catch((e) => setError(e.message)) }}>Try again</button> : <><span className="spinner" />Checking access…</>}</div> : kiteLogin ? <form onSubmit={submit} aria-label="Administrator Kite login">
          <div className="field-group"><label htmlFor="admin-api-key">API Key</label><input id="admin-api-key" name="api_key" type="text" autoComplete="off" autoCapitalize="none" spellCheck={false} required maxLength={128} value={apiKey} onChange={(e) => setApiKey(e.target.value)} disabled={busy} placeholder="Enter your administrator API key" /></div>
          <div className="field-group"><label htmlFor="admin-api-secret">API Secret</label><input id="admin-api-secret" name="api_secret" type="password" autoComplete="off" required maxLength={128} value={apiSecret} onChange={(e) => setApiSecret(e.target.value)} disabled={busy} placeholder="Enter your administrator API secret" /></div>
          <button className="primary-button" disabled={busy}>{busy ? 'Checking administrator access…' : 'Sign in as administrator'}</button>
          <p className="field-help">Use the Kite app credentials configured for the Spicy Pips owner. Your secret is checked on the server and stays out of browser storage.</p>
          <details className="callback-setup"><summary>One-time Kite app setup</summary><p>If Zerodha needs a new sign-in, set your Kite app’s Redirect URL to:</p><code>{['127.0.0.1', 'localhost'].includes(window.location.hostname) ? 'http://127.0.0.1:8000/api/auth/callback' : `${window.location.origin}/api/auth/callback`}</code></details>
        </form> : !session.configured && !setup ? <DismissibleNotice><div className="notice" role="status">The owner account has not been configured. Start the local app with its launcher to create your account, or configure the owner directly on your hosting server.</div></DismissibleNotice> : <form onSubmit={submit} aria-label="Administrator sign in">
          <div className="field-group"><label htmlFor="owner-email">Administrator email</label><input id="owner-email" type="email" autoComplete="username" required maxLength={254} value={email} onChange={(e) => setEmail(e.target.value)} disabled={busy} /></div>
          <div className="field-group"><label htmlFor="owner-password">Password</label><input id="owner-password" type="password" autoComplete={setup ? 'new-password' : 'current-password'} required minLength={setup ? 12 : 1} maxLength={256} value={password} onChange={(e) => setPassword(e.target.value)} disabled={busy} />{setup && <p className="field-help">Use at least 12 characters and a password unique to Spicy Pips.</p>}</div>
          {setup && <div className="field-group"><label htmlFor="owner-confirm">Confirm password</label><input id="owner-confirm" type="password" autoComplete="new-password" required value={confirm} onChange={(e) => setConfirm(e.target.value)} disabled={busy} /></div>}
          <button className="primary-button" disabled={busy}>{busy ? 'Signing in…' : setup ? 'Create administrator account' : 'Open administrative terminal'}</button>
        </form>}
        {session && session.kite_login_available && (session.configured || setup) && <button type="button" className="text-button switch-account" disabled={busy} onClick={() => { setLoginMode(kiteLogin ? 'password' : 'kite'); setPassword(''); setConfirm(''); setApiKey(''); setApiSecret(''); setError('') }}>{kiteLogin ? 'Use owner email and password instead' : 'Use API key and secret instead'}</button>}
        <div className="card-footer">Only your configured administrator credentials grant access.</div>
      </section>
    </main><footer className="page-footer"><span>Spicy Pips · PRIVATE WORKSPACE</span><a href="/">User sign in with Google</a></footer>
  </div>
}
