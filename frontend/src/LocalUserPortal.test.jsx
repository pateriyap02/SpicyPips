import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import LocalUserPortal from './LocalUserPortal.jsx'

vi.mock('./Terminal.jsx', () => ({ default: ({ session, privateWorkspace, onSaveWorkspace, onSignOut }) => <div><button onClick={onSignOut}>Sign out</button><p>Customer {session.display_name}</p><p>Private stars: {privateWorkspace.watchlist.join(',')}</p><button onClick={() => onSaveWorkspace({ ...privateWorkspace, watchlist: ['CCC'] })}>Save my stars</button></div> }))

const alice = { id: 'user-a', display_name: 'Alice', email: 'a@example.com', role: 'user' }
const bob = { id: 'user-b', display_name: 'Bob', email: 'b@example.com', role: 'user' }
const password = 'test-only-password-123'
const response = (data, status = 200) => Promise.resolve({ ok: status < 400, status, json: async () => data })

function fetchMock(initialUser = null) {
  let user = initialUser
  const mock = vi.fn((path, options = {}) => {
    if (path === '/api/users/session') return response({ authenticated: Boolean(user), user })
    if (path === '/api/users/signup') { user = alice; return response({ authenticated: true, user }, 201) }
    if (path === '/api/users/login') { user = JSON.parse(options.body).email === bob.email ? bob : alice; return response({ authenticated: true, user }) }
    if (path === '/api/users/logout') { user = null; return response({ authenticated: false, user: null }) }
    if (path === '/api/users/workspace') return response({ watchlist: [user?.id === bob.id ? 'BBB' : 'AAA'], preferences: { sort: 'recent' } })
    throw new Error(`Unexpected request: ${path}`)
  })
  vi.stubGlobal('fetch', mock)
  return mock
}

beforeEach(() => { vi.stubGlobal('BroadcastChannel', undefined); window.history.replaceState(null, '', '/') })

describe('working user account login', () => {
  it('shows the public About Us page link on the local account form', async () => {
    fetchMock()
    render(<LocalUserPortal />)
    await screen.findByLabelText('Email address')
    expect(screen.getByRole('link', { name: 'About Us' })).toHaveAttribute('href', '/about')
  })

  it('keeps an existing local session available without exposing password login', async () => {
    const fetch = fetchMock(alice)
    render(<LocalUserPortal existingSessionOnly />)
    expect(await screen.findByText('Customer Alice')).toBeInTheDocument()
    expect(screen.getByText('Private stars: AAA')).toBeInTheDocument()
    expect(screen.queryByLabelText('Email address')).not.toBeInTheDocument()
    expect(screen.queryByLabelText('Password')).not.toBeInTheDocument()
    expect(fetch.mock.calls.some(([path]) => path === '/api/users/session')).toBe(true)
  })

  it('restores a saved customer session and loads its private data without exposing credentials', async () => {
    const fetch = fetchMock(alice)
    const storage = vi.spyOn(Storage.prototype, 'setItem')
    render(<LocalUserPortal />)
    expect(await screen.findByText('Customer Alice')).toBeInTheDocument()
    expect(screen.getByText('Private stars: AAA')).toBeInTheDocument()
    expect(screen.queryByLabelText('Password')).not.toBeInTheDocument()
    expect(fetch.mock.calls[1][1]).toEqual(expect.objectContaining({ credentials: 'same-origin', headers: { 'X-MyAlgo-User': alice.id } }))
    expect(storage).not.toHaveBeenCalled()
  })

  it('creates an account, opens the personal terminal, and clears credentials on logout', async () => {
    const fetch = fetchMock()
    render(<LocalUserPortal />)
    await screen.findByLabelText('Email address')
    expect(screen.getByRole('link', { name: 'About Us' })).toHaveAttribute('href', '/about')
    await userEvent.click(screen.getByRole('tab', { name: 'Create account' }))
    await userEvent.type(screen.getByLabelText('Your name'), 'Alice')
    await userEvent.type(screen.getByLabelText('Email address'), alice.email)
    await userEvent.type(screen.getByLabelText('Password', { exact: true }), password)
    await userEvent.type(screen.getByLabelText('Confirm password'), password)
    await userEvent.click(screen.getByRole('button', { name: 'Create my account' }))
    expect(await screen.findByText('Customer Alice')).toBeInTheDocument()
    const call = fetch.mock.calls.find(([url]) => url === '/api/users/signup')
    expect(JSON.parse(call[1].body)).toEqual({ display_name: 'Alice', email: alice.email, password })
    await userEvent.click(screen.getByRole('button', { name: 'Sign out' }))
    expect(await screen.findByLabelText('Password', { exact: true })).toHaveValue('')
    expect(screen.queryByText('Private stars: AAA')).not.toBeInTheDocument()
  })

  it('checks password confirmation before sending registration', async () => {
    const fetch = fetchMock()
    render(<LocalUserPortal />)
    await screen.findByLabelText('Email address')
    await userEvent.click(screen.getByRole('tab', { name: 'Create account' }))
    fireEvent.change(screen.getByLabelText('Your name'), { target: { value: 'Alice' } })
    fireEvent.change(screen.getByLabelText('Email address'), { target: { value: alice.email } })
    fireEvent.change(screen.getByLabelText('Password', { exact: true }), { target: { value: password } })
    fireEvent.change(screen.getByLabelText('Confirm password'), { target: { value: 'different-password' } })
    fireEvent.submit(screen.getByRole('form', { name: 'Create user account' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('The passwords do not match.')
    expect(fetch.mock.calls.every(([url]) => url !== '/api/users/signup')).toBe(true)
  })

  it('shows a rejection, clears the rejected password, and allows retry', async () => {
    const fetch = fetchMock()
    render(<LocalUserPortal />)
    fireEvent.change(await screen.findByLabelText('Email address'), { target: { value: alice.email } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'wrong' } })
    fetch.mockImplementationOnce(() => response({ detail: 'The email or password is incorrect.' }, 401))
    await userEvent.click(screen.getByRole('button', { name: 'Open my terminal' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('The email or password is incorrect.')
    expect(screen.getByLabelText('Password')).toHaveValue('')
    expect(screen.getByRole('button', { name: 'Open my terminal' })).toBeEnabled()
    expect(screen.queryByText('Customer Alice')).not.toBeInTheDocument()
  })

  it('removes all private UI when a session ends', async () => {
    fetchMock(alice)
    render(<LocalUserPortal />)
    expect(await screen.findByText('Private stars: AAA')).toBeInTheDocument()
    window.dispatchEvent(new Event('myalgo:user-expired'))
    expect(await screen.findByLabelText('Email address')).toBeInTheDocument()
    expect(screen.queryByText('Private stars: AAA')).not.toBeInTheDocument()
  })

  it('keeps the previous account workspace out of the next account login', async () => {
    fetchMock(alice)
    render(<LocalUserPortal />)
    await userEvent.click(await screen.findByRole('button', { name: 'Sign out' }))
    await userEvent.type(await screen.findByLabelText('Email address'), bob.email)
    await userEvent.type(screen.getByLabelText('Password'), password)
    await userEvent.click(screen.getByRole('button', { name: 'Open my terminal' }))
    expect(await screen.findByText('Customer Bob')).toBeInTheDocument()
    expect(screen.getByText('Private stars: BBB')).toBeInTheDocument()
    expect(screen.queryByText('Private stars: AAA')).not.toBeInTheDocument()
  })

  it('does not let a delayed session check restore a previous account after switching', async () => {
    const fetch = fetchMock(alice)
    render(<LocalUserPortal />)
    await screen.findByText('Customer Alice')
    let resolveOldSession
    fetch.mockImplementationOnce(() => new Promise((resolve) => { resolveOldSession = resolve }))
    window.dispatchEvent(new Event('focus'))
    await userEvent.click(screen.getByRole('button', { name: 'Sign out' }))
    await userEvent.type(await screen.findByLabelText('Email address'), bob.email)
    await userEvent.type(screen.getByLabelText('Password'), password)
    await userEvent.click(screen.getByRole('button', { name: 'Open my terminal' }))
    await screen.findByText('Customer Bob')
    resolveOldSession(await response({ authenticated: true, user: alice }))
    await waitFor(() => expect(screen.getByText('Customer Bob')).toBeInTheDocument())
    expect(screen.queryByText('Customer Alice')).not.toBeInTheDocument()
  })
})
