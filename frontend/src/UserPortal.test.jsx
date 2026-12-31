import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import UserPortal, { UserWorkspace } from './UserPortal.jsx'
import { createClient } from '@supabase/supabase-js'

vi.mock('@supabase/supabase-js', () => ({ createClient: vi.fn() }))
vi.mock('./Terminal.jsx', () => ({ default: ({ privateWorkspace, onSaveWorkspace, requestMarket }) => <div><p>Private stars: {privateWorkspace.watchlist.join(',')}</p><button onClick={() => onSaveWorkspace({ ...privateWorkspace, watchlist: ['BBB'] })}>Save private stars</button><button onClick={() => requestMarket('/api/terminal')}>Read market</button></div> }))
const response = (data) => Promise.resolve({ ok: true, json: async () => data })
const session = { user: { id: 'user-a', email: 'a@example.com' }, access_token: 'verified-user-token' }

function clientMock(workspace = { watchlist: ['AAA'], preferences: { sort: 'recent' } }) {
  const query = { select: vi.fn().mockReturnThis(), eq: vi.fn().mockReturnThis(), maybeSingle: vi.fn().mockResolvedValue({ data: workspace }), upsert: vi.fn().mockResolvedValue({}), insert: vi.fn().mockResolvedValue({}), order: vi.fn().mockReturnThis(), limit: vi.fn().mockResolvedValue({ data: [] }) }
  return { from: vi.fn(() => query), query, auth: { getSession: vi.fn().mockResolvedValue({ data: { session } }), onAuthStateChange: vi.fn(() => ({ data: { subscription: { unsubscribe: vi.fn() } } })), stopAutoRefresh: vi.fn(), signInWithOtp: vi.fn().mockResolvedValue({}), signInWithOAuth: vi.fn().mockResolvedValue({}), signOut: vi.fn().mockResolvedValue({}) } }
}

describe('customer sign-in preparation', () => {
  it('shows an honest unavailable state without a configured project', async () => {
    vi.stubGlobal('fetch', vi.fn(() => response({ configured: false })))
    render(<UserPortal />)
    expect(await screen.findByText('Google sign-in is not configured for this app yet. Please contact the administrator.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Continue with Google' })).toBeDisabled()
    expect(screen.queryByRole('form')).not.toBeInTheDocument()
    expect(screen.queryByLabelText('Email address')).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Administrator sign in' })).toHaveAttribute('href', '/admin')
    expect(screen.getByRole('link', { name: 'About Us' })).toHaveAttribute('href', '/about')
    expect(screen.queryByLabelText('API Secret')).not.toBeInTheDocument()
  })

  it('offers only branded Google sign-in for existing and new accounts', async () => {
    const client = clientMock()
    client.auth.getSession.mockResolvedValue({ data: { session: null } })
    vi.mocked(createClient).mockReturnValue(client)
    vi.stubGlobal('fetch', vi.fn((path) => response(path === '/api/user/config'
      ? { provider: 'supabase', configured: true, url: 'https://example.supabase.co', publishable_key: 'sb_publishable_example', google_enabled: true }
      : path === '/api/user/availability' ? { available: true } : { status: 'no_matching_local_account' })))
    render(<UserPortal />)
    const button = await screen.findByRole('button', { name: 'Continue with Google' })
    expect(button.querySelector('svg')).toHaveAttribute('aria-hidden', 'true')
    expect(screen.getByText('New to Spicy Pips? Google creates your account the first time you continue.')).toBeInTheDocument()
    expect(screen.queryByRole('form')).not.toBeInTheDocument()
    expect(screen.queryByLabelText('Email address')).not.toBeInTheDocument()
    expect(client.auth.signInWithOtp).not.toHaveBeenCalled()
    await userEvent.click(button)
    expect(client.auth.signInWithOAuth).toHaveBeenCalledWith({ provider: 'google', options: { redirectTo: window.location.origin + '/' } })
    expect(createClient).toHaveBeenCalledWith('https://example.supabase.co', 'sb_publishable_example', { auth: { flowType: 'pkce', detectSessionInUrl: true } })
  })

  it('shows the identity migration blocker instead of exposing legacy login methods', async () => {
    vi.stubGlobal('fetch', vi.fn((path) => response(path === '/api/user/config' ? { provider: 'local', configured: true, google_enabled: false } : { authenticated: false, user: null })))
    render(<UserPortal />)
    expect(await screen.findByText(/This deployment still uses local Spicy Pips accounts/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Continue with Google' })).toBeDisabled()
    expect(screen.queryByRole('form')).not.toBeInTheDocument()
    expect(screen.queryByLabelText('Password')).not.toBeInTheDocument()
    expect(screen.queryByRole('tab', { name: 'Create account' })).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Administrator sign in' })).toHaveAttribute('href', '/admin')
  })

  it('shows an actionable error when Supabase cannot initiate Google OAuth', async () => {
    const client = clientMock()
    client.auth.getSession.mockResolvedValue({ data: { session: null } })
    client.auth.signInWithOAuth.mockResolvedValue({ error: new Error('provider unavailable') })
    vi.mocked(createClient).mockReturnValue(client)
    vi.stubGlobal('fetch', vi.fn(() => response({ provider: 'supabase', configured: true, url: 'https://example.supabase.co', publishable_key: 'sb_publishable_example', google_enabled: true })))
    render(<UserPortal />)
    await userEvent.click(await screen.findByRole('button', { name: 'Continue with Google' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Google sign-in could not be opened. Please try again.')
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument()
  })

  it('restores the Supabase session detected from the Google return to the site root', async () => {
    const client = clientMock()
    vi.mocked(createClient).mockReturnValue(client)
    vi.stubGlobal('fetch', vi.fn((path) => response(path === '/api/user/config'
      ? { provider: 'supabase', configured: true, url: 'https://example.supabase.co', publishable_key: 'sb_publishable_example', google_enabled: true }
      : path === '/api/user/availability' ? { available: true } : { status: 'no_matching_local_account' })))
    render(<UserPortal />)
    expect(await screen.findByText('Private stars: AAA')).toBeInTheDocument()
    expect(client.auth.getSession).toHaveBeenCalledTimes(2)
    expect(createClient).toHaveBeenCalledWith('https://example.supabase.co', 'sb_publishable_example', { auth: { flowType: 'pkce', detectSessionInUrl: true } })
  })

  it('opens a Google workspace without an account-mismatch warning when unrelated local accounts exist', async () => {
    const client = clientMock()
    vi.mocked(createClient).mockReturnValue(client)
    vi.stubGlobal('fetch', vi.fn((path) => response(path === '/api/user/config'
      ? { provider: 'supabase', configured: true, url: 'https://example.supabase.co', publishable_key: 'sb_publishable_example', google_enabled: true }
      : path === '/api/user/availability' ? { available: true } : { status: 'unmatched_local_accounts' })))
    render(<UserPortal />)
    expect(await screen.findByText('Private stars: AAA')).toBeInTheDocument()
    expect(screen.queryByText(/does not match the existing local Spicy Pips account/)).not.toBeInTheDocument()
    expect(screen.queryByText(/map it safely/)).not.toBeInTheDocument()
  })

  it('shows Google sign-in without checking market availability before authentication', async () => {
    const client = clientMock()
    client.auth.getSession.mockResolvedValue({ data: { session: null } })
    vi.mocked(createClient).mockReturnValue(client)
    const fetch = vi.fn((path) => response(path === '/api/user/config'
      ? { provider: 'supabase', configured: true, url: 'https://example.supabase.co', publishable_key: 'sb_publishable_example', google_enabled: true }
      : { available: false }))
    vi.stubGlobal('fetch', fetch)
    render(<UserPortal />)
    expect(await screen.findByRole('button', { name: 'Continue with Google' })).toBeEnabled()
    expect(fetch.mock.calls.map(([path]) => path)).toEqual(['/api/user/config'])
  })

  it('keeps the private workspace available with a market connection notice', async () => {
    const client = clientMock()
    vi.mocked(createClient).mockReturnValue(client)
    vi.stubGlobal('fetch', vi.fn((path) => response(path === '/api/user/config'
      ? { provider: 'supabase', configured: true, url: 'https://example.supabase.co', publishable_key: 'sb_publishable_example', google_enabled: true }
      : path === '/api/user/availability' ? { available: false, message: 'The administrator needs to reconnect the market.' }
        : { status: 'no_matching_local_account' })))
    render(<UserPortal />)
    await screen.findByRole('button', { name: 'Check again' })
    expect(screen.getByText('The administrator needs to reconnect the market.')).toBeInTheDocument()
    expect(await screen.findByText('Private stars: AAA')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Check again' })).toBeInTheDocument()
  })

  it('opens the workspace when the market is available', async () => {
    const client = clientMock()
    vi.mocked(createClient).mockReturnValue(client)
    const fetch = vi.fn((path) => response(path === '/api/user/config'
      ? { provider: 'supabase', configured: true, url: 'https://example.supabase.co', publishable_key: 'sb_publishable_example', google_enabled: true }
      : path === '/api/user/availability' ? { available: true } : { status: 'no_matching_local_account' }))
    vi.stubGlobal('fetch', fetch)
    render(<UserPortal />)
    expect(await screen.findByText('Private stars: AAA')).toBeInTheDocument()
    expect(fetch).toHaveBeenCalledWith('/api/user/availability', { cache: 'no-store' })
  })

  it('rechecks on focus and opens the workspace after the administrator reconnects', async () => {
    const client = clientMock()
    vi.mocked(createClient).mockReturnValue(client)
    let checks = 0
    vi.stubGlobal('fetch', vi.fn((path) => response(path === '/api/user/config'
      ? { provider: 'supabase', configured: true, url: 'https://example.supabase.co', publishable_key: 'sb_publishable_example', google_enabled: true }
      : path === '/api/user/availability' ? { available: ++checks > 1, message: 'Kite needs to be reconnected.' }
        : { status: 'no_matching_local_account' })))
    render(<UserPortal />)
    await screen.findByRole('button', { name: 'Check again' })
    window.dispatchEvent(new Event('focus'))
    expect(await screen.findByText('Private stars: AAA')).toBeInTheDocument()
  })

  it('loads only the current account and scopes every private save to its user ID', async () => {
    const client = clientMock()
    const storage = vi.spyOn(Storage.prototype, 'setItem')
    vi.stubGlobal('fetch', vi.fn(() => response({})))
    render(<UserWorkspace client={client} session={session} onSignOut={vi.fn()} />)
    expect(await screen.findByText('Private stars: AAA')).toBeInTheDocument()
    expect(client.query.eq).toHaveBeenCalledWith('user_id', 'user-a')
    await userEvent.click(screen.getByRole('button', { name: 'Save private stars' }))
    expect(client.query.upsert).toHaveBeenCalledWith(expect.objectContaining({ user_id: 'user-a', watchlist: ['BBB'] }), { onConflict: 'user_id' })
    expect(await screen.findByText('Private stars: BBB')).toBeInTheDocument()
    expect(storage).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Read market' }))
    await waitFor(() => expect(fetch).toHaveBeenCalledWith('/api/terminal', expect.objectContaining({ credentials: 'omit', headers: { Authorization: 'Bearer verified-user-token' } })))
  })

  it('keeps a failed private save from replacing the displayed watchlist', async () => {
    const client = clientMock()
    client.query.upsert.mockResolvedValue({ error: { message: 'denied' } })
    render(<UserWorkspace client={client} session={session} onSignOut={vi.fn()} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Save private stars' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Your changes could not be saved.')
    expect(screen.getByText('Private stars: AAA')).toBeInTheDocument()
  })
})
