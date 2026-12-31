import DismissibleNotice from './DismissibleNotice.jsx'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import BrandLogo from './BrandLogo.jsx'
import UserWorkspace from './UserWorkspace.jsx'
import { accountRequest, localWorkspaceStore } from './userStorage.js'
import GoogleLoginButton from './GoogleLoginButton.jsx'
import { useAppTheme } from './theme.js'
import SiteHeaderActions from './AboutLink.jsx'

export default function LocalUserPortal({ existingSessionOnly = false }) {
  const theme = useAppTheme()
  const [user, setUser] = useState(null)
  const [checking, setChecking] = useState(true)
  const [mode, setMode] = useState('login')
  const [displayName, setDisplayName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmation, setConfirmation] = useState('')
  const [visiblePassword, setVisiblePassword] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  const channel = useRef(null)
  const authRevision = useRef(0)
  const creating = mode === 'signup'
  const storage = useMemo(() => localWorkspaceStore(user?.id), [user?.id])
  const session = useMemo(() => ({ user }), [user])

  useEffect(() => {
    let active = true
    const controller = new AbortController()
    async function restore() {
      const revision = authRevision.current
      try {
        const result = await accountRequest('/api/users/session', { signal: controller.signal })
        if (active && revision === authRevision.current) setUser(result.user)
      } catch (err) { if (active && err.name !== 'AbortError') setError(err.message) }
      finally { if (active) setChecking(false) }
    }
    function expired() { authRevision.current += 1; setUser(null); setPassword(''); setConfirmation('') }
    restore()
    window.addEventListener('focus', restore)
    window.addEventListener('myalgo:user-expired', expired)
    const timer = setInterval(restore, 60000)
    if (typeof BroadcastChannel !== 'undefined') {
      channel.current = new BroadcastChannel('myalgo-user-access')
      channel.current.onmessage = () => { expired(); restore() }
    }
    return () => { active = false; controller.abort(); clearInterval(timer); window.removeEventListener('focus', restore); window.removeEventListener('myalgo:user-expired', expired); channel.current?.close(); channel.current = null }
  }, [retry])

  useEffect(() => { document.title = user ? 'My workspace · Spicy Pips' : existingSessionOnly ? 'Google sign-in · Spicy Pips' : creating ? 'Create account · Spicy Pips' : 'User sign in · Spicy Pips' }, [user, creating, existingSessionOnly])

  const marketRequest = useCallback((path, options) => accountRequest(path, options), [])

  function changeMode(next) {
    setMode(next); setEmail(''); setPassword(''); setConfirmation(''); setVisiblePassword(false); setError('')
  }

  async function authenticate(event) {
    event.preventDefault()
    if (busy) return
    if (creating && password !== confirmation) { setError('The passwords do not match.'); return }
    authRevision.current += 1
    setBusy(true); setError('')
    try {
      const credentials = { email: email.trim(), password, ...(creating ? { display_name: displayName.trim() } : {}) }
      const result = await accountRequest(`/api/users/${creating ? 'signup' : 'login'}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(credentials) })
      setPassword(''); setConfirmation(''); setEmail(''); setDisplayName(''); setVisiblePassword(false)
      authRevision.current += 1
      setUser(result.user)
      channel.current?.postMessage('account-changed')
    } catch (err) { setError(err.message) }
    finally { setBusy(false) }
  }

  async function signOut() {
    authRevision.current += 1
    setError('')
    try {
      await accountRequest('/api/users/logout', { method: 'POST' })
      authRevision.current += 1
      setUser(null); setPassword(''); setConfirmation(''); setMode('login')
      channel.current?.postMessage('account-changed')
    } catch (err) { setError(err.message) }
  }

  if (user && !checking) return <>{error && <DismissibleNotice><div className="notice error-notice portal-global-error" role="alert">{error}</div></DismissibleNotice>}<UserWorkspace key={user.id} session={session} storage={storage} requestMarket={marketRequest} onSignOut={signOut} /></>

  if (existingSessionOnly) return <div className="app-shell" data-theme={theme}>
    <header className="topbar"><a className="brand" href="/" aria-label="Spicy Pips home"><BrandLogo /></a><SiteHeaderActions /></header>
    <main className="connection-layout">
      <section className="intro"><span className="eyebrow">A CLEARER VIEW OF THE MARKET</span><h1>Your market.<br /><span>Your workspace.</span></h1><p className="intro-copy">Sign in with Google to open your personal market terminal.</p></section>
      <section className="login-card owner-card google-login-card" aria-labelledby="google-login-title">
        <div className="card-topline"><span className="owner-lock" aria-hidden="true">↗</span><span className="connection-badge">Spicy Pips ACCOUNT</span></div>
        <h2 id="google-login-title">Google sign-in required</h2>
        <p className="card-description">This deployment still uses local Spicy Pips accounts. Their records remain stored safely; they need to be migrated to Supabase before Google sign-in can replace their current sign-in.</p>
        <GoogleLoginButton disabled />
        {checking ? <div className="checking-state" role="status"><span className="spinner" />Checking for an existing session…</div> : error ? <DismissibleNotice><div className="notice error-notice" role="alert">{error}<button type="button" className="text-button retry-button" onClick={() => setRetry((n) => n + 1)}>Retry</button></div></DismissibleNotice> : <DismissibleNotice><div className="notice google-config-notice" role="status">Google sign-in is not enabled for this Spicy Pips deployment yet.</div></DismissibleNotice>}
        <div className="card-footer">Your account. Your watchlist. Your research.</div>
      </section>
    </main><footer className="page-footer"><span>Spicy Pips · MARKET TERMINAL</span><a href="/admin">Administrator sign in</a></footer>
  </div>

  return <div className="app-shell" data-theme={theme}>
    <header className="topbar"><a className="brand" href="/" aria-label="Spicy Pips home"><BrandLogo /></a><SiteHeaderActions /></header>
    <main className="connection-layout user-access-layout">
      <section className="intro"><span className="eyebrow">A CLEARER VIEW OF THE MARKET</span><h1>Your market.<br /><span>Your workspace.</span></h1><p className="intro-copy">Follow breakout signals and keep your research in a space that belongs to you.</p><ol className="steps"><li><span className="step-number">01</span><div><strong>Sign in with your account</strong><p>Use your email and password to pick up where you left off.</p></div></li><li><span className="step-number">02</span><div><strong>Build your own watchlist</strong><p>Your starred stocks and preferences stay with your account.</p></div></li><li><span className="step-number">03</span><div><strong>Keep your research together</strong><p>Save market snapshots that only your account can open.</p></div></li></ol><div className="privacy-note"><p><strong>Your personal workspace stays private.</strong><br />Market signals are shared. Your watchlist and saved reports are yours.</p></div></section>
      <section className="login-card user-access-card" aria-labelledby="user-access-title"><div className="card-topline"><span className="owner-lock" aria-hidden="true">↗</span><span className="connection-badge">Spicy Pips ACCOUNT</span></div>
        <div className="account-tabs" role="tablist" aria-label="Account access"><button role="tab" aria-selected={!creating} aria-controls="user-access-panel" id="signin-tab" onClick={() => changeMode('login')} disabled={busy}>Sign in</button><button role="tab" aria-selected={creating} aria-controls="user-access-panel" id="signup-tab" onClick={() => changeMode('signup')} disabled={busy}>Create account</button></div>
        <div id="user-access-panel" role="tabpanel" aria-labelledby={creating ? 'signup-tab' : 'signin-tab'}>
          <h2 id="user-access-title">{creating ? 'Create your account' : 'Welcome back'}</h2><p className="card-description">{creating ? 'Start your private Spicy Pips workspace.' : 'Sign in to your personal market terminal.'}</p>
          {error && <DismissibleNotice><div className="notice error-notice" role="alert">{error}</div></DismissibleNotice>}
          {checking ? <div className="checking-state" role="status"><span className="spinner" />Checking your account…</div> : <form key={mode} name={creating ? 'myalgo-user-registration' : 'myalgo-user-login'} onSubmit={authenticate} aria-label={creating ? 'Create user account' : 'User sign in'}>
            {creating && <div className="field-group"><label htmlFor="user-name">Your name</label><input id="user-name" name="myalgo_user_name" type="text" autoComplete="section-myalgo-signup name" required maxLength={80} value={displayName} onChange={(e) => setDisplayName(e.target.value)} disabled={busy} placeholder="Enter your name" /></div>}
            <div className="field-group"><label htmlFor="account-email">Email address</label><input id="account-email" name="myalgo_user_email" type="email" autoComplete={creating ? 'section-myalgo-signup email' : 'section-myalgo-user email'} required maxLength={254} value={email} onChange={(e) => setEmail(e.target.value)} disabled={busy} placeholder="you@example.com" /></div>
            <div className="field-group"><label htmlFor="account-password">Password</label><div className="password-field"><input id="account-password" name="myalgo_user_password" type={visiblePassword ? 'text' : 'password'} autoComplete={creating ? 'section-myalgo-signup new-password' : 'section-myalgo-user current-password'} required minLength={creating ? 12 : 1} maxLength={256} value={password} onChange={(e) => setPassword(e.target.value)} disabled={busy} placeholder={creating ? 'Choose a password' : 'Enter your password'} aria-describedby={creating ? 'password-guidance' : undefined} /><button type="button" onClick={() => setVisiblePassword((current) => !current)} aria-label={visiblePassword ? 'Hide password' : 'Show password'} disabled={busy}>{visiblePassword ? 'Hide' : 'Show'}</button></div>{creating && <p id="password-guidance" className="field-help">Use at least 12 characters. Choose a password unique to Spicy Pips.</p>}</div>
            {creating && <div className="field-group"><label htmlFor="account-confirm">Confirm password</label><input id="account-confirm" name="myalgo_user_password_confirmation" type="password" autoComplete="section-myalgo-signup new-password" required maxLength={256} value={confirmation} onChange={(e) => setConfirmation(e.target.value)} disabled={busy} placeholder="Enter your password again" /></div>}
            <button className="primary-button" disabled={busy}>{busy ? (creating ? 'Creating account…' : 'Signing in…') : creating ? 'Create my account' : 'Open my terminal'}</button>
            {!creating && <p className="account-switch-copy">New to Spicy Pips? <button type="button" className="text-button" onClick={() => changeMode('signup')}>Create an account</button></p>}
            {error && <button type="button" className="text-button switch-account" onClick={() => { setError(''); setRetry((n) => n + 1) }}>Check connection again</button>}
          </form>}
        </div>
        <div className="card-footer">Your account. Your watchlist. Your research.</div>
      </section>
    </main><footer className="page-footer"><span>Spicy Pips · MARKET TERMINAL</span><a href="/admin">Administrator sign in</a></footer>
  </div>
}
