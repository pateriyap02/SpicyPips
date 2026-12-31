import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, it, vi } from 'vitest'
import UserWorkspace from './UserWorkspace.jsx'

it('lets a signed-in Google user retry an HTML market error without losing their workspace', async () => {
  const session = { user: { id: 'google-user', email: 'trader@example.com' }, access_token: 'user-token' }
  const query = {
    select: vi.fn().mockReturnThis(), eq: vi.fn().mockReturnThis(),
    maybeSingle: vi.fn().mockResolvedValue({ data: { watchlist: ['AAA'], preferences: { sort: 'recent' } } }),
  }
  const client = { from: vi.fn(() => query), auth: { getSession: vi.fn().mockResolvedValue({ data: { session } }) } }
  let recovered = false
  const fetch = vi.fn(async (path) => {
    if (path === '/api/user/profile') return { ok: true, json: async () => ({ display_name: 'Trader' }) }
    if (!recovered) return {
      ok: false, status: 502,
      json: async () => JSON.parse('<!doctype html><title>Hosting error</title>'),
    }
    return { ok: true, json: async () => ({ stocks: [], signals: [], summary: { selected_count: 0, universe_count: 0 }, settings: {}, job: null }) }
  })
  vi.stubGlobal('fetch', fetch)
  const signOut = vi.fn()
  render(<UserWorkspace client={client} session={session} onSignOut={signOut} />)
  const notice = await screen.findByRole('alert', { name: 'Market terminal error' })
  expect(notice).toHaveTextContent('Spicy Pips is temporarily unavailable. Please retry in a moment.')
  expect(notice).not.toHaveTextContent('Unexpected token')
  recovered = true
  await userEvent.click(within(notice).getByRole('button', { name: 'Retry', exact: true }))
  await waitFor(() => expect(screen.queryByRole('alert', { name: 'Market terminal error' })).not.toBeInTheDocument())
  expect(screen.getByRole('button', { name: /Watchlist\s*1/ })).toBeInTheDocument()
  expect(signOut).not.toHaveBeenCalled()
  expect(fetch).toHaveBeenCalledWith('/api/terminal', expect.objectContaining({ headers: { Authorization: 'Bearer user-token' }, credentials: 'omit' }))
})
