import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import AdminPortal from './AdminPortal.jsx'

const response = (data, ok = true) => Promise.resolve({ ok, json: async () => data })
const owner = { authenticated: true, configured: true, kite_login_available: false, identity: { email: 'owner@example.com', role: 'admin' } }

function mockFetch(...values) {
  const mock = vi.fn()
  values.forEach((value) => mock.mockImplementationOnce(() => value))
  vi.stubGlobal('fetch', mock)
  return mock
}
const content = (signOut) => <div>Private Kite management<button onClick={signOut}>Sign out</button></div>

describe('owner access boundary', () => {
  it('keeps the Kite form hidden until the owner signs in', async () => {
    const fetch = mockFetch(response({ authenticated: false, configured: true }), response(owner))
    const storage = vi.spyOn(Storage.prototype, 'setItem')
    render(<AdminPortal>{content}</AdminPortal>)
    expect(screen.queryByText('Private Kite management')).not.toBeInTheDocument()
    expect(await screen.findByRole('link', { name: 'About Us' })).toHaveAttribute('href', '/about')
    fireEvent.change(await screen.findByLabelText('Administrator email'), { target: { value: 'owner@example.com' } })
    fireEvent.change(screen.getByLabelText('Password', { exact: true }), { target: { value: 'my-private-password' } })
    await userEvent.click(screen.getByRole('button', { name: 'Open administrative terminal' }))
    expect(await screen.findByText('Private Kite management')).toBeInTheDocument()
    expect(fetch.mock.calls.map(([url]) => url)).toEqual(['/api/admin/session', '/api/admin/login'])
    expect(storage).not.toHaveBeenCalled()
  })

  it('does not offer registration when local setup is unavailable', async () => {
    mockFetch(response({ authenticated: false, configured: false, setup_available: false }))
    render(<AdminPortal>{content}</AdminPortal>)
    expect(await screen.findByText(/^The owner account has not been configured/)).toBeInTheDocument()
    expect(screen.queryByLabelText('Password')).not.toBeInTheDocument()
  })

  it('checks password confirmation before creating the single owner', async () => {
    const fetch = mockFetch(response({ authenticated: false, configured: false, setup_available: true }))
    render(<AdminPortal>{content}</AdminPortal>)
    fireEvent.change(await screen.findByLabelText('Administrator email'), { target: { value: 'owner@example.com' } })
    fireEvent.change(screen.getByLabelText('Password', { exact: true }), { target: { value: 'long-enough-password' } })
    fireEvent.change(screen.getByLabelText('Confirm password'), { target: { value: 'different-password' } })
    fireEvent.submit(screen.getByRole('form'))
    expect(await screen.findByRole('alert')).toHaveTextContent('The passwords do not match.')
    expect(fetch).toHaveBeenCalledTimes(1)
  })

  it('removes private UI after successful server logout', async () => {
    const fetch = mockFetch(response(owner), response({ authenticated: false }))
    render(<AdminPortal>{content}</AdminPortal>)
    await userEvent.click(await screen.findByRole('button', { name: 'Sign out' }))
    expect(await screen.findByLabelText('Administrator email')).toBeInTheDocument()
    expect(screen.queryByText('Private Kite management')).not.toBeInTheDocument()
    expect(fetch.mock.calls[1][0]).toBe('/api/admin/logout')
  })

  it('removes the owner workspace when the session ends', async () => {
    mockFetch(response(owner), response({ authenticated: false, configured: true }))
    render(<AdminPortal>{content}</AdminPortal>)
    expect(await screen.findByText('Private Kite management')).toBeInTheDocument()
    window.dispatchEvent(new Event('myalgo:admin-expired'))
    await waitFor(() => expect(screen.queryByText('Private Kite management')).not.toBeInTheDocument())
  })
})

describe('direct administrator Kite login', () => {
  it('shows API credentials directly without requiring an owner email account', async () => {
    const fetch = mockFetch(response({ authenticated: false, configured: false, kite_login_available: true }), response(owner))
    const storage = vi.spyOn(Storage.prototype, 'setItem')
    render(<AdminPortal>{content}</AdminPortal>)
    fireEvent.change(await screen.findByLabelText('API Key'), { target: { value: 'ownerkey' } })
    fireEvent.change(screen.getByLabelText('API Secret'), { target: { value: 'ownersecret' } })
    expect(screen.getByLabelText('API Secret')).toHaveAttribute('type', 'password')
    expect(screen.queryByLabelText('Administrator email')).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Sign in as administrator' }))
    expect(await screen.findByText('Private Kite management')).toBeInTheDocument()
    expect(fetch.mock.calls[1][0]).toBe('/api/admin/kite-login')
    expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({ api_key: 'ownerkey', api_secret: 'ownersecret' })
    expect(storage).not.toHaveBeenCalled()
  })

  it.each([
    ['http://127.0.0.1:8000/api/auth/authorize?flow=randomstate', undefined],
    ['https://spicypips.com/api/auth/authorize?flow=randomstate', 'https://spicypips.com/api/auth/callback'],
  ])('opens the configured broker login bridge and clears both fields: %s', async (url, callback_url) => {
    mockFetch(response({ authenticated: false, configured: false, kite_login_available: true }), response({ authenticated: true, authorization_url: url, callback_url }))
    const navigate = vi.fn()
    render(<AdminPortal navigate={navigate}>{content}</AdminPortal>)
    fireEvent.change(await screen.findByLabelText('API Key'), { target: { value: 'ownerkey' } })
    fireEvent.change(screen.getByLabelText('API Secret'), { target: { value: 'ownersecret' } })
    await userEvent.click(screen.getByRole('button', { name: 'Sign in as administrator' }))
    await waitFor(() => expect(navigate).toHaveBeenCalledWith(url))
    expect(screen.getByLabelText('API Key')).toHaveValue('')
    expect(screen.getByLabelText('API Secret')).toHaveValue('')
  })

  it('retains the credentials window after a rejection and allows retry', async () => {
    mockFetch(response({ authenticated: false, configured: false, kite_login_available: true }), response({ detail: 'The administrator API key or API secret is incorrect.' }, false))
    render(<AdminPortal>{content}</AdminPortal>)
    fireEvent.change(await screen.findByLabelText('API Key'), { target: { value: 'anotherkey' } })
    fireEvent.change(screen.getByLabelText('API Secret'), { target: { value: 'wrongsecret' } })
    await userEvent.click(screen.getByRole('button', { name: 'Sign in as administrator' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('The administrator API key or API secret is incorrect.')
    expect(screen.queryByText('Private Kite management')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Sign in as administrator' })).toBeEnabled()
  })

  it('keeps the API credentials window available after administrator logout', async () => {
    mockFetch(response({ ...owner, configured: false, kite_login_available: true }), response({ authenticated: false }))
    render(<AdminPortal>{content}</AdminPortal>)
    await userEvent.click(await screen.findByRole('button', { name: 'Sign out' }))
    expect(await screen.findByLabelText('API Key')).toBeInTheDocument()
  })
})
