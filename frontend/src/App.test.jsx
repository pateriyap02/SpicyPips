import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import RootApp, { KitePortal as App } from './App.jsx'

vi.mock('./Terminal.jsx', () => ({ default: ({ session, onConnection }) => <div><h3>You’re connected</h3><p>{session.display_name}</p><button onClick={onConnection}>Use another login</button></div> }))

const signedOut = { connected: false, state: 'signed_out', has_saved_session: false }
const connected = { connected: true, state: 'connected', has_saved_session: true,
  display_name: 'Example', expires_at: '2026-11-08T06:00:00+05:30' }
const response = (data, ok = true) => Promise.resolve({ ok, json: () => Promise.resolve(data) })

function mockFetch(...results) {
  const mock = vi.fn()
  results.forEach((result) => mock.mockImplementationOnce(() => result))
  vi.stubGlobal('fetch', mock)
  return mock
}

describe('Kite login', () => {
  it('routes the site root to Google sign-in without checking the market gate', async () => {
    window.history.pushState({}, '', '/')
    const fetch = mockFetch(response({ provider: 'supabase', configured: false, google_enabled: false }))
    render(<RootApp />)
    expect(await screen.findByText('Google sign-in is not configured for this app yet. Please contact the administrator.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Continue with Google' })).toBeDisabled()
    expect(fetch.mock.calls.map(([path]) => path)).toEqual(['/api/user/config'])
  })

  it('keeps /admin separate and provides a return link to user Google sign-in', async () => {
    window.history.pushState({}, '', '/admin')
    mockFetch(response({ authenticated: false, configured: false, setup_available: false, kite_login_available: false }))
    render(<RootApp />)
    expect(await screen.findByRole('heading', { name: 'Administrator sign in' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'User sign in with Google' })).toHaveAttribute('href', '/')
    window.history.pushState({}, '', '/')
  })

  it('offers a clear user Google sign-in link from the administration portal', async () => {
    mockFetch(response(signedOut))
    render(<App administration />)
    expect(await screen.findByRole('link', { name: 'User sign in with Google' })).toHaveAttribute('href', '/')
    expect(screen.getByRole('link', { name: 'About Us' })).toHaveAttribute('href', '/about')
  })

  it('restores a saved backend session without submitting credentials', async () => {
    const fetch = mockFetch(response(connected))
    const storage = vi.spyOn(Storage.prototype, 'setItem')
    render(<App />)
    expect(await screen.findByText('You’re connected')).toBeInTheDocument()
    expect(screen.getByText('Example')).toBeInTheDocument()
    expect(fetch).toHaveBeenCalledTimes(1)
    expect(fetch.mock.calls[0][0]).toBe('/api/auth/status')
    expect(storage).not.toHaveBeenCalled()
    expect(screen.queryByLabelText('API Secret')).not.toBeInTheDocument()
  })

  it('posts the three fields and clears them after a successful login', async () => {
    const fetch = mockFetch(response(signedOut), response(connected))
    const user = userEvent.setup()
    render(<App />)
    await user.type(await screen.findByLabelText('API Key'), 'examplekey')
    await user.type(screen.getByLabelText('API Secret'), 'examplesecret')
    await user.click(screen.getByRole('button', { name: 'Enter a request token manually instead' }))
    await user.type(screen.getByLabelText('Request Token'), 'exampletoken')
    await user.click(screen.getByRole('button', { name: 'Login' }))
    expect(await screen.findByText('You’re connected')).toBeInTheDocument()
    expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({ api_key: 'examplekey', api_secret: 'examplesecret', request_token: 'exampletoken' })
    expect(fetch.mock.calls[1][1].method).toBe('POST')
    await user.click(screen.getByRole('button', { name: 'Use another login' }))
    expect(screen.getByLabelText('API Secret')).toHaveValue('')
    expect(screen.getByLabelText('Request Token')).toHaveValue('')
    expect(screen.getByLabelText('API Key')).toHaveValue('')
  })

  it('shows a login rejection and allows another attempt', async () => {
    mockFetch(response(signedOut), response({ detail: 'Get a fresh request token.' }, false))
    render(<App />)
    fireEvent.change(await screen.findByLabelText('API Key'), { target: { value: 'key' } })
    fireEvent.change(screen.getByLabelText('API Secret'), { target: { value: 'secret' } })
    await userEvent.click(screen.getByRole('button', { name: 'Enter a request token manually instead' }))
    fireEvent.change(screen.getByLabelText('Request Token'), { target: { value: 'token' } })
    fireEvent.submit(screen.getByRole('form', { name: 'Kite login' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Get a fresh request token.')
    expect(screen.getByRole('button', { name: 'Login' })).toBeEnabled()
  })

  it('never includes the secret or request token in the Kite login link', async () => {
    mockFetch(response(signedOut))
    render(<App />)
    fireEvent.change(await screen.findByLabelText('API Key'), { target: { value: 'publickey' } })
    fireEvent.change(screen.getByLabelText('API Secret'), { target: { value: 'secretvalue' } })
    await userEvent.click(screen.getByRole('button', { name: 'Enter a request token manually instead' }))
    fireEvent.change(screen.getByLabelText('Request Token'), { target: { value: 'privatevalue' } })
    expect(screen.getByRole('link', { name: 'Open Kite login' })).toHaveAttribute('href', 'https://kite.zerodha.com/connect/login?v=3&api_key=publickey')
  })

  it('keeps a saved login during a temporary outage and can retry', async () => {
    mockFetch(response({ ...signedOut, state: 'unavailable', has_saved_session: true,
      message: 'Your saved login has been kept.' }), response(connected))
    render(<App />)
    expect(await screen.findByText('Your login is saved')).toBeInTheDocument()
    expect(screen.queryByLabelText('API Secret')).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Check again' }))
    expect(await screen.findByText('You’re connected')).toBeInTheDocument()
  })

  it('asks for a fresh login when the saved session expires', async () => {
    mockFetch(response({ ...signedOut, state: 'expired', message: 'Your Kite session has expired.' }))
    render(<App />)
    expect(await screen.findByLabelText('API Key')).toBeInTheDocument()
    expect(screen.getByText('Your Kite session has expired.')).toBeInTheDocument()
  })

  it('shows a useful error if the backend cannot be reached', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))
    render(<App />)
    expect(await screen.findByRole('alert')).toHaveTextContent('Cannot reach the local login service.')
    await waitFor(() => expect(screen.getByRole('button', { name: 'Try again' })).toBeEnabled())
  })

  it('uses only API key and secret for automatic login', async () => {
    const url = 'http://127.0.0.1:8000/api/auth/authorize?flow=example'
    const fetch = mockFetch(response(signedOut), response({ authorization_url: url }))
    const navigate = vi.fn()
    render(<App navigate={navigate} />)
    await userEvent.type(await screen.findByLabelText('API Key'), 'examplekey')
    await userEvent.type(screen.getByLabelText('API Secret'), 'examplesecret')
    expect(screen.queryByLabelText('Request Token')).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Login' }))
    await waitFor(() => expect(navigate).toHaveBeenCalledWith(url))
    expect(fetch.mock.calls[1][0]).toBe('/api/auth/start')
    expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({ api_key: 'examplekey', api_secret: 'examplesecret' })
    expect(screen.getByLabelText('API Secret')).toHaveValue('')
  })
})
