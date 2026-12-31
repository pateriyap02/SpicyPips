// Both stores expose the same account-scoped workspace operations.
export async function accountRequest(path, options = {}) {
  let response
  try { response = await fetch(path, { ...options, credentials: 'same-origin', cache: 'no-store' }) }
  catch (error) {
    if (error.name === 'AbortError') throw error
    throw new Error('Cannot reach Spicy Pips. Check your connection and try again.')
  }
  let result
  try { result = await response.json() } catch { throw new Error('Spicy Pips could not complete this request. Please retry.') }
  if (response.status === 503 && result.code === 'market_closed') window.dispatchEvent(new CustomEvent('myalgo:market-closed', { detail: result }))
  if (response.status === 401) window.dispatchEvent(new Event('myalgo:user-expired'))
  if (!response.ok) {
    const failure = new Error(typeof result.detail === 'string' ? result.detail : 'This request could not be completed. Please retry.')
    failure.code = result.code
    failure.status = response.status
    throw failure
  }
  return result
}

export function localWorkspaceStore(userId) {
  const headers = { 'X-MyAlgo-User': userId || '' }
  const read = (path) => accountRequest(path, { headers })
  const write = (path, body) => accountRequest(path, { method: 'POST', headers: { ...headers, 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  return {
    loadWorkspace: () => read('/api/users/workspace'),
    saveWorkspace: (value) => write('/api/users/workspace', { watchlist: value.watchlist, preferences: value.preferences }),
    listReports: async () => (await read('/api/users/reports')).reports,
    createReport: (title) => write('/api/users/reports', { title }),
    getReport: (id) => read(`/api/users/reports/${encodeURIComponent(id)}`),
    deleteReport: (id) => write(`/api/users/reports/${encodeURIComponent(id)}/delete`, {}),
  }
}

export function supabaseWorkspaceStore(client, userId) {
  async function unwrap(query) {
    const { data, error } = await query
    if (error) throw error
    return data
  }
  return {
    loadWorkspace: () => unwrap(client.from('user_workspaces').select('watchlist,preferences').eq('user_id', userId).maybeSingle()),
    saveWorkspace: (value) => unwrap(client.from('user_workspaces').upsert({ watchlist: value.watchlist, preferences: value.preferences, user_id: userId, updated_at: new Date().toISOString() }, { onConflict: 'user_id' })),
    listReports: () => unwrap(client.from('saved_reports').select('id,title,created_at').eq('user_id', userId).order('created_at', { ascending: false }).limit(50)),
    createReport: (title, snapshot) => unwrap(client.from('saved_reports').insert({ user_id: userId, title, snapshot })),
    getReport: (id) => unwrap(client.from('saved_reports').select('id,title,snapshot,created_at').eq('user_id', userId).eq('id', id).single()),
    deleteReport: (id) => unwrap(client.from('saved_reports').delete().eq('user_id', userId).eq('id', id)),
  }
}

export async function migrateLocalWorkspace(client, session) {
  let response
  try {
    response = await fetch('/api/user/local-migration', {
      cache: 'no-store',
      credentials: 'omit',
      headers: { Authorization: `Bearer ${session.access_token}` },
    })
  } catch {
    throw new Error('The existing workspace could not be checked. Your local copy is still safe; retry when the app is connected.')
  }
  let result
  try { result = await response.json() } catch { throw new Error('The existing workspace could not be checked. Please retry.') }
  if (!response.ok) throw new Error(result.detail || 'The existing workspace could not be checked. Please retry.')
  // Older servers used a separate status when unrelated local accounts existed.
  // Neither case requires a migration or prevents this Google user's sign-in.
  if (['no_matching_local_account', 'unmatched_local_accounts'].includes(result.status)) return { migrated: false, reports: 0 }
  if (result.status !== 'migration_available') throw new Error('The existing workspace could not be checked. Please retry.')

  const userId = session.user.id
  const existingWorkspace = await client.from('user_workspaces').select('watchlist,preferences').eq('user_id', userId).maybeSingle()
  if (existingWorkspace.error) throw new Error('Supabase could not read the private workspace tables. The local copy is still safe; check that the workspace SQL migration and access policies are installed.')
  const watchlist = [...new Set([...(existingWorkspace.data?.watchlist || []), ...(result.workspace.watchlist || [])])]
  if (watchlist.length > 1000) throw new Error('Your existing and Google workspaces together exceed the supported watchlist size. Your local data is still safe; contact the administrator.')

  const remoteIds = new Set()
  for (let offset = 0; ; offset += 1000) {
    const page = await client.from('saved_reports').select('id').eq('user_id', userId).range(offset, offset + 999)
    if (page.error) throw new Error('Supabase could not read saved reports. The local copy is still safe; check that the workspace SQL migration and access policies are installed.')
    for (const row of page.data || []) remoteIds.add(row.id)
    if ((page.data || []).length < 1000) break
  }
  const reports = (result.reports || []).filter((report) => !remoteIds.has(report.id)).map((report) => ({
    id: report.id,
    user_id: userId,
    title: report.title,
    snapshot: report.snapshot,
    created_at: report.created_at,
  }))
  if (reports.length) {
    const inserted = await client.from('saved_reports').insert(reports)
    if (inserted.error) throw new Error('Supabase could not copy the saved reports. The local copy is still safe; retry or ask the administrator to review the migration.')
  }

  const savedWorkspace = await client.from('user_workspaces').upsert({
    user_id: userId,
    watchlist,
    preferences: existingWorkspace.data?.preferences || result.workspace.preferences,
    updated_at: new Date().toISOString(),
  }, { onConflict: 'user_id' })
  if (savedWorkspace.error) throw new Error('Supabase could not save the migrated workspace. The local copy is still safe; retry or ask the administrator to review the migration.')
  let historicalAnalyses = 0
  try {
    const completed = await fetch('/api/user/local-migration/complete', {
      method: 'POST', cache: 'no-store', credentials: 'omit',
      headers: { Authorization: `Bearer ${session.access_token}` },
    })
    const completion = await completed.json()
    if (!completed.ok) throw new Error(completion.detail || 'The existing historical analyses could not be moved.')
    historicalAnalyses = completion.historical_analyses_moved || 0
  } catch (error) {
    throw new Error(`${error.message || 'Historical analyses could not be moved.'} Your private workspace and reports are already safe in your Google account; retry the migration to finish.`)
  }
  return { migrated: true, reports: result.reports.length, historicalAnalyses }
}
