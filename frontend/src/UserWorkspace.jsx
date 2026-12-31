import DismissibleNotice from './DismissibleNotice.jsx'
import { useCallback, useEffect, useMemo, useState } from 'react'
import Terminal from './Terminal.jsx'
import StockName from './StockName.jsx'
import { supabaseWorkspaceStore } from './userStorage.js'
import { readUserProfile } from './userProfileApi.js'
import { getAppTheme } from './theme.js'
import { SitePageHeader } from './AboutLink.jsx'
import { readApiJson } from './apiResponse.js'

export default function UserWorkspace({ client, session, onSignOut, storage, requestMarket }) {
  const [buyIntent, setBuyIntent] = useState(null)
  const [workspace, setWorkspace] = useState(null)
  const [error, setError] = useState('')
  const [reports, setReports] = useState([])
  const [showReports, setShowReports] = useState(false)
  const [selectedReport, setSelectedReport] = useState(null)
  const [saving, setSaving] = useState(false)
  const [retry, setRetry] = useState(0)
  const [accountProfile, setAccountProfile] = useState(null)
  const [profileLoading, setProfileLoading] = useState(true)
  const [profileError, setProfileError] = useState('')
  const [profileRetry, setProfileRetry] = useState(0)
  const userId = session.user.id
  const store = useMemo(() => storage || supabaseWorkspaceStore(client, userId), [storage, client, userId])

  useEffect(() => {
    let active = true
    setWorkspace(null); setReports([]); setError('')
    store.loadWorkspace().then((data) => {
      if (active) setWorkspace(data || { watchlist: [], preferences: { sort: 'recent' } })
    }).catch(() => { if (active) setError('Your private workspace could not be loaded. Please retry.') })
    return () => { active = false }
  }, [store, userId, retry])

  useEffect(() => {
    if (!client) { setProfileLoading(false); setProfileError(''); return }
    let active = true
    setProfileLoading(true); setProfileError('')
    readUserProfile(client).then((value) => { if (active) setAccountProfile(value) })
      .catch((err) => { if (active) setProfileError(err.message) })
      .finally(() => { if (active) setProfileLoading(false) })
    return () => { active = false }
  }, [client, userId, profileRetry])

  const marketRequest = useCallback(async (path, options = {}) => {
    if (requestMarket) return requestMarket(path, options)
    const { data, error } = await client.auth.getSession()
    if (error || !data.session) throw new Error('Your session has ended. Sign in again to continue.')
    const response = await fetch(path, { ...options, cache: 'no-store', credentials: 'omit', headers: { ...options.headers, Authorization: `Bearer ${data.session.access_token}` } })
    const result = await readApiJson(response)
    if (response.status === 503 && result.code === 'market_closed') window.dispatchEvent(new CustomEvent('myalgo:market-closed', { detail: result }))
    if (!response.ok) {
      const failure = new Error(result.detail || 'The market feed is unavailable. Please retry.')
      failure.code = result.code
      failure.status = response.status
      throw failure
    }
    return result
  }, [client, requestMarket])

  const downloadPrivate = useCallback(async (path) => {
    const headers = { 'X-MyAlgo-Account-Scope': 'user' }
    let credentials = 'same-origin'
    if (client) {
      const { data, error } = await client.auth.getSession()
      if (error || !data.session) throw new Error('Your session has ended. Sign in again to continue.')
      headers.Authorization = `Bearer ${data.session.access_token}`
      credentials = 'omit'
    }
    const response = await fetch(path, { cache: 'no-store', credentials, headers })
    if (!response.ok) {
      let detail = 'The download could not be completed. Please retry.'
      try { detail = (await response.json()).detail || detail } catch {}
      throw new Error(detail)
    }
    return response.blob()
  }, [client])

  async function saveWorkspace(next) {
    setError('')
    try {
      await store.saveWorkspace(next)
      setWorkspace(next)
      return true
    } catch { setError('Your changes could not be saved. Please retry.'); return false }
  }

  async function loadReports() {
    setError('')
    try {
      const data = await store.listReports()
      setReports(data); setSelectedReport(null); setShowReports(true)
    } catch { setError('Your saved reports could not be loaded.') }
  }

  async function saveReport() {
    setSaving(true); setError('')
    try {
      const data = await marketRequest('/api/terminal')
      const snapshot = { summary: data.summary, signals: data.signals, watchlist: workspace.watchlist }
      const title = `Market snapshot · ${new Date().toLocaleString('en-IN')}`
      try { await store.createReport(title, snapshot) } catch { throw new Error('This report could not be saved. Please retry.') }
      await loadReports()
    } catch (err) { setError(err.message) }
    finally { setSaving(false) }
  }

  async function openReport(id) {
    setError('')
    try { setSelectedReport(await store.getReport(id)) }
    catch { setError('This report could not be opened.') }
  }

  async function deleteReport(id) {
    try { await store.deleteReport(id); await loadReports() }
    catch { setError('This report could not be deleted.') }
  }

  const userSession = useMemo(() => ({
    display_name: accountProfile?.display_name || session.user.display_name || session.user.user_metadata?.full_name || session.user.user_metadata?.name || session.user.email || 'My account',
    email: session.user.email,
  }), [accountProfile?.display_name, session.user.display_name, session.user.email, session.user.user_metadata?.full_name, session.user.user_metadata?.name])
  if (!workspace) return <div className="app-shell portal-status-shell" data-theme={getAppTheme()}><SitePageHeader /><div className="portal-loading portal-status-content" role="status">{error ? <><DismissibleNotice><p role="alert">{error}</p></DismissibleNotice><button className="text-button" onClick={() => setRetry((n) => n + 1)}>Retry loading</button><button className="text-button" onClick={onSignOut}>Sign out</button></> : 'Loading your private workspace…'}</div></div>
  return <>
    {error && <DismissibleNotice><div className="notice error-notice portal-global-error" role="alert">{error}</div></DismissibleNotice>}
    <Terminal buyIntent={buyIntent} key={userId} session={userSession} customer requestMarket={marketRequest} downloadPrivate={downloadPrivate} privateWorkspace={workspace} onSaveWorkspace={saveWorkspace} onConnection={onSignOut} onSignOut={onSignOut} onSaveReport={saveReport} reportsBusy={saving} onOpenReports={loadReports} accountClient={client} accountProfile={accountProfile} accountProfileLoading={profileLoading} accountProfileError={profileError} onAccountProfileChange={setAccountProfile} onAccountProfileReload={() => setProfileRetry((count) => count + 1)} />
    {showReports && <div className="dialog-scrim" onClick={() => setShowReports(false)}><section className="stock-dialog saved-reports" role="dialog" aria-modal="true" aria-labelledby="saved-title" onClick={(e) => e.stopPropagation()}><div className="detail-header"><h2 id="saved-title">My saved reports</h2><button className="t-button" onClick={() => setShowReports(false)} autoFocus>Close</button></div><p>Private snapshots of the shared market feed, saved to your account.</p>{!reports.length && <p>No reports saved yet. Save a market snapshot to keep it here.</p>}<ul>{reports.map((report) => <li key={report.id}><button className="text-button" onClick={() => openReport(report.id)}>{report.title}</button><button className="text-button" onClick={() => deleteReport(report.id)} aria-label={`Delete ${report.title}`}>Delete</button></li>)}</ul>{selectedReport && <article><h3>{selectedReport.title}</h3><p>{selectedReport.snapshot.signals?.length || 0} selected signals · {selectedReport.snapshot.watchlist?.length || 0} watched stocks</p><div className="table-scroll"><table className="stocks-table"><thead><tr><th>Stock</th><th>Entry</th><th>Stop</th><th>Target</th></tr></thead><tbody>{(selectedReport.snapshot.signals || []).map((signal, i) => <tr key={`${signal.symbol}-${i}`}><td><StockName buyable onBuy={() => { setShowReports(false); setBuyIntent({ symbol: signal.symbol }) }} symbol={signal.symbol} isin={signal.isin} companyName={signal.company_name} /></td><td>{signal.entry}</td><td >{signal.stop_loss}</td><td >{signal.target}</td></tr>)}</tbody></table></div></article>}</section></div>}
  </>
}

