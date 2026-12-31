import DismissibleNotice from './DismissibleNotice.jsx'
import { useEffect, useState } from 'react'
import BrandLogo from './BrandLogo.jsx'
import { createClient } from '@supabase/supabase-js'
import LocalUserPortal from './LocalUserPortal.jsx'
import GoogleLoginButton from './GoogleLoginButton.jsx'
import UserWorkspace from './UserWorkspace.jsx'
import { migrateLocalWorkspace } from './userStorage.js'
import { useAppTheme } from './theme.js'
import { readApiJson } from './apiResponse.js'
import SiteHeaderActions, { SitePageHeader } from './AboutLink.jsx'
export { default as UserWorkspace } from './UserWorkspace.jsx'

export default function UserPortal() {
  const theme = useAppTheme()
  const [config, setConfig] = useState(null)
  const [client, setClient] = useState(null)
  const [session, setSession] = useState(null)
  const [checking, setChecking] = useState(true)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [retry, setRetry] = useState(0)
  const [migrationStatus, setMigrationStatus] = useState('idle')
  const [migrationError, setMigrationError] = useState('')
  const [migrationRetry, setMigrationRetry] = useState(0)
  const [marketStatus, setMarketStatus] = useState(null)
  const [marketError, setMarketError] = useState('')
  const [marketRetry, setMarketRetry] = useState(0)

  useEffect(() => {
    let active = true, subscription, authClient
    setChecking(true)
    setError('')

    async function initialize() {
      const response = await fetch('/api/user/config', { cache: 'no-store' })
      if (!response.ok) throw new Error('Google sign-in is temporarily unavailable. Please retry.')
      const options = await readApiJson(response)
      if (!active) return
      setConfig(options)
      if (options.provider === 'local' || !options.configured) return

      authClient = createClient(options.url, options.publishable_key, {
        auth: { flowType: 'pkce', detectSessionInUrl: true },
      })
      setClient(authClient)
      const { data, error: sessionError } = await authClient.auth.getSession()
      if (sessionError) throw new Error('Your Google sign-in could not be completed. Please try again.')
      if (!active) return
      setSession(data.session)
      subscription = authClient.auth.onAuthStateChange((_event, next) => {
        if (active) setSession(next)
      }).data.subscription
    }

    initialize().catch((err) => {
      if (active) setError(err.message)
    }).finally(() => {
      if (active) setChecking(false)
    })

    return () => {
      active = false
      subscription?.unsubscribe()
      authClient?.auth.stopAutoRefresh()
    }
  }, [retry])

  useEffect(() => {
    if (!session || !client) {
      setMigrationStatus('idle')
      setMigrationError('')
      return
    }
    let active = true
    setMigrationStatus('checking')
    setMigrationError('')
    migrateLocalWorkspace(client, session).then(() => {
      if (active) {
        setMigrationStatus('done')
      }
    }).catch((err) => {
      if (active) {
        setMigrationError(err.message || 'Your previous workspace could not be moved to this Google account. Its local copy is still safe. Retry, or contact the administrator for help.')
        setMigrationStatus('error')
      }
    })
    return () => { active = false }
  }, [session?.user?.id, client, migrationRetry])

  useEffect(() => {
    if (!session || !client || migrationStatus !== 'done') {
      setMarketStatus(null)
      setMarketError('')
      return
    }
    let active = true
    let revision = 0
    async function checkMarket() {
      const current = ++revision
      try {
        const response = await fetch('/api/user/availability', { cache: 'no-store' })
        if (!response.ok) throw new Error('The market connection could not be checked. Please try again.')
        const result = await readApiJson(response)
        if (active && current === revision) {
          setMarketStatus(result.available === true ? result : { ...result, available: false })
          setMarketError('')
        }
      } catch (err) {
        if (active && current === revision) {
          setMarketStatus({ available: false, message: 'Market availability could not be checked.' })
          setMarketError(err.message || 'The market connection could not be checked. Please try again.')
        }
      }
    }
    function marketClosed(event) {
      revision += 1
      setMarketStatus({ available: false, message: event.detail?.detail || 'The administrator needs to reconnect the market.' })
    }
    checkMarket()
    const timer = setInterval(checkMarket, 5000)
    window.addEventListener('focus', checkMarket)
    window.addEventListener('myalgo:market-closed', marketClosed)
    return () => {
      active = false
      revision += 1
      clearInterval(timer)
      window.removeEventListener('focus', checkMarket)
      window.removeEventListener('myalgo:market-closed', marketClosed)
    }
  }, [session?.user?.id, client, migrationStatus, marketRetry])

  async function googleLogin() {
    if (!client || config?.provider !== 'supabase' || !config.google_enabled || busy) return
    setBusy(true)
    setError('')
    try {
      const { error: oauthError } = await client.auth.signInWithOAuth({
        provider: 'google',
        options: { redirectTo: window.location.origin + '/' },
      })
      if (oauthError) throw new Error('Google sign-in could not be opened. Please try again.')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  async function signOut() {
    const { error: signOutError } = await client.auth.signOut()
    if (signOutError) {
      setError('Sign-out could not be completed. Please retry.')
      return
    }
    setSession(null)
    setError('')
  }

  if (!checking && config?.provider === 'local') {
    return <LocalUserPortal existingSessionOnly />
  }

  if (!checking && session && client) {
    if (migrationStatus === 'error') return <div className="app-shell portal-status-shell" data-theme={theme}><SitePageHeader /><div className="portal-loading portal-status-content" role="region" aria-label="Workspace migration required">
      <DismissibleNotice><p className="notice error-notice" role="alert">{migrationError}</p></DismissibleNotice>
      <button className="primary-button" onClick={() => setMigrationRetry((n) => n + 1)}>Retry workspace migration</button>
      <button className="text-button" onClick={signOut}>Sign out</button>
      <a href="/admin">Administrator sign in</a>
    </div></div>
    if (migrationStatus !== 'done') return <div className="app-shell portal-status-shell" data-theme={theme}><SitePageHeader /><div className="portal-loading portal-status-content" role="status"><span className="spinner" />Preparing your Google workspace…</div></div>
    if (marketStatus === null) return <div className="app-shell portal-status-shell" data-theme={theme}><SitePageHeader /><div className="portal-loading portal-status-content" role="status"><span className="spinner" />Checking market connection…</div></div>
    return <>{error && <DismissibleNotice><div className="notice error-notice portal-global-error" role="alert">{error}</div></DismissibleNotice>}{marketStatus && !marketStatus.available && <DismissibleNotice><div className={`notice market-paused-banner ${marketError ? 'error-notice' : ''}`} role={marketError ? 'alert' : 'status'}>{marketError || marketStatus.message || 'The market connection is unavailable. Your Google account remains signed in; market features resume when the administrator reconnects.'}<button type="button" className="text-button" onClick={() => setMarketRetry((n) => n + 1)}>Check again</button></div></DismissibleNotice>}<UserWorkspace key={session.user.id} client={client} session={session} onSignOut={signOut} /></>
  }

  const googleReady = config?.provider === 'supabase' && config.configured && config.google_enabled
  const localProvider = config?.provider === 'local'
  const configurationMessage = localProvider
    ? 'This deployment still uses local Spicy Pips accounts. Those accounts and saved workspaces are preserved; they need to be migrated to Supabase before Google sign-in can replace their current sign-in.'
    : config?.provider === 'supabase' && config.configured
      ? 'Google sign-in is not enabled for this app yet. Please contact the administrator.'
      : 'Google sign-in is not configured for this app yet. Please contact the administrator.'

  return <div className="app-shell" data-theme={theme}>
    <header className="topbar"><a className="brand" href="/" aria-label="Spicy Pips home"><BrandLogo /></a><SiteHeaderActions /></header>
    <main className="connection-layout">
      <section className="intro">
        <span className="eyebrow">A CLEARER VIEW OF THE MARKET</span>
        <h1>Your market.<br /><span>Your workspace.</span></h1>
        <p className="intro-copy">Explore breakout signals, build your watchlist, and keep your research together.</p>
        <ol className="steps">
          <li><span className="step-number">01</span><div><strong>Sign in or create an account</strong><p>Use your Google account to open your personal Spicy Pips workspace.</p></div></li>
          <li><span className="step-number">02</span><div><strong>Make the terminal yours</strong><p>Your watchlist and preferences follow your account.</p></div></li>
          <li><span className="step-number">03</span><div><strong>Keep your research private</strong><p>Only you can open your saved market reports.</p></div></li>
        </ol>
      </section>
      <section className="login-card owner-card google-login-card" aria-labelledby="google-login-title">
        <div className="card-topline"><span className="owner-lock" aria-hidden="true">↗</span><span className="connection-badge">Spicy Pips ACCOUNT</span></div>
        <h2 id="google-login-title">Welcome to Spicy Pips</h2>
        <p className="card-description">Sign in or create your personal market terminal with Google.</p>
        {error && <DismissibleNotice><div className="notice error-notice" role="alert">{error}<button type="button" className="text-button retry-button" onClick={() => setRetry((n) => n + 1)}>Retry</button></div></DismissibleNotice>}
        {checking ? <>
          <GoogleLoginButton disabled />
          <div className="checking-state google-checking-state" role="status"><span className="spinner" />Checking Google sign-in…</div>
        </> : <>
          <GoogleLoginButton onClick={googleLogin} disabled={!googleReady} busy={busy} />
          {googleReady ? <p className="google-account-note">New to Spicy Pips? Google creates your account the first time you continue.</p> : <DismissibleNotice><div className="notice google-config-notice" role="status">{configurationMessage}</div></DismissibleNotice>}
        </>}
        <div className="card-footer">Your account. Your watchlist. Your research.</div>
      </section>
    </main>
    <footer className="page-footer"><span>Spicy Pips · MARKET TERMINAL</span><a href="/admin">Administrator sign in</a></footer>
  </div>
}
