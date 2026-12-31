import { describe, expect, it, vi } from 'vitest'
import { migrateLocalWorkspace } from './userStorage.js'

const session = { access_token: 'verified-google-token', user: { id: 'google-user-id' } }
const payload = {
  status: 'migration_available',
  workspace: { watchlist: ['AAA', 'BBB'], preferences: { sort: 'az' } },
  reports: [{ id: 'local-report', title: 'Research', snapshot: { watchlist: ['AAA'] }, created_at: '2026-01-01T00:00:00Z' }],
}
const response = (data, ok = true) => Promise.resolve({ ok, json: async () => data })

function supabaseMock(existingWorkspace = null, existingReportIds = []) {
  const workspace = {
    select: vi.fn().mockReturnThis(),
    eq: vi.fn().mockReturnThis(),
    maybeSingle: vi.fn().mockResolvedValue({ data: existingWorkspace, error: null }),
    upsert: vi.fn().mockResolvedValue({ error: null }),
  }
  const reports = {
    select: vi.fn().mockReturnThis(),
    eq: vi.fn().mockReturnThis(),
    range: vi.fn().mockResolvedValue({ data: existingReportIds.map((id) => ({ id })), error: null }),
    insert: vi.fn().mockResolvedValue({ error: null }),
  }
  const client = { from: vi.fn((name) => name === 'user_workspaces' ? workspace : reports) }
  return { client, workspace, reports }
}

describe('verified local-workspace migration', () => {
  it('merges without overwriting Google workspace preferences or duplicating reports', async () => {
    vi.stubGlobal('fetch', vi.fn(() => response(payload)))
    const { client, workspace, reports } = supabaseMock({ watchlist: ['BBB', 'CCC'], preferences: { sort: 'recent' } }, ['existing-report'])

    await expect(migrateLocalWorkspace(client, session)).resolves.toEqual({ migrated: true, reports: 1, historicalAnalyses: 0 })
    expect(fetch).toHaveBeenCalledWith('/api/user/local-migration', expect.objectContaining({ headers: { Authorization: 'Bearer verified-google-token' }, credentials: 'omit' }))
    expect(reports.insert).toHaveBeenCalledWith([{ ...payload.reports[0], user_id: 'google-user-id' }])
    expect(workspace.upsert).toHaveBeenCalledWith({
      user_id: 'google-user-id',
      watchlist: ['BBB', 'CCC', 'AAA'],
      preferences: { sort: 'recent' },
      updated_at: expect.any(String),
    }, { onConflict: 'user_id' })
  })

  it('does not create data for a new Google account with no local account', async () => {
    vi.stubGlobal('fetch', vi.fn(() => response({ status: 'no_matching_local_account' })))
    const { client, workspace, reports } = supabaseMock()
    await expect(migrateLocalWorkspace(client, session)).resolves.toEqual({ migrated: false, reports: 0 })
    expect(workspace.upsert).not.toHaveBeenCalled()
    expect(reports.insert).not.toHaveBeenCalled()
  })

  it('allows sign-in on an email mismatch while leaving local data untouched', async () => {
    vi.stubGlobal('fetch', vi.fn(() => response({ status: 'unmatched_local_accounts' })))
    const { client, workspace, reports } = supabaseMock()
    await expect(migrateLocalWorkspace(client, session)).resolves.toEqual({ migrated: false, reports: 0 })
    expect(client.from).not.toHaveBeenCalled()
    expect(workspace.upsert).not.toHaveBeenCalled()
    expect(reports.insert).not.toHaveBeenCalled()
  })

  it('refuses to lose local data when the Supabase schema is unavailable', async () => {
    vi.stubGlobal('fetch', vi.fn(() => response(payload)))
    const { client, workspace } = supabaseMock()
    workspace.maybeSingle.mockResolvedValue({ data: null, error: new Error('missing table') })
    await expect(migrateLocalWorkspace(client, session)).rejects.toThrow(/local copy is still safe/)
    expect(workspace.upsert).not.toHaveBeenCalled()
  })
})
