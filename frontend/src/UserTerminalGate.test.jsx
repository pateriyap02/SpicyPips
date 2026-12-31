import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import UserTerminalGate from './UserTerminalGate.jsx'

const response = (data) => Promise.resolve({ ok: true, json: async () => data })
const ready = { available: true, message: 'Ready' }
const closed = { available: false, message: 'The administrator must connect Kite first.' }

function mockFetch(...results) {
  const mock = vi.fn()
  results.forEach((result) => mock.mockImplementationOnce(() => result))
  vi.stubGlobal('fetch', mock)
  return mock
}

const content = <div>User sign-in and private terminal</div>

describe('administrator prerequisite for user terminals', () => {
  it('never mounts user sign-in until readiness is verified', async () => {
    const fetch = mockFetch(response(closed))
    render(<UserTerminalGate>{content}</UserTerminalGate>)
    expect(screen.queryByText('User sign-in and private terminal')).not.toBeInTheDocument()
    expect(await screen.findByRole('status')).toHaveTextContent('The administrator must')
    expect(screen.getByRole('link', { name: /Administrator sign in/ })).toHaveAttribute('href', '/admin')
    expect(screen.getByRole('link', { name: 'About Us' })).toHaveAttribute('href', '/about')
    expect(fetch.mock.calls[0][0]).toBe('/api/user/availability')
  })

  it('shows user login after the administrator connects', async () => {
    mockFetch(response(closed), response(ready))
    render(<UserTerminalGate>{content}</UserTerminalGate>)
    await userEvent.click(await screen.findByRole('button', { name: 'Check again' }))
    expect(await screen.findByText('User sign-in and private terminal')).toBeInTheDocument()
  })

  it('removes an open user terminal when an API reports the administrator disconnected', async () => {
    mockFetch(response(ready))
    render(<UserTerminalGate>{content}</UserTerminalGate>)
    await screen.findByText('User sign-in and private terminal')
    act(() => window.dispatchEvent(new CustomEvent('myalgo:market-closed', { detail: { detail: 'The administrator signed out.' } })))
    expect(screen.queryByText('User sign-in and private terminal')).not.toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent('The administrator signed out.')
  })

  it('checks again on focus and closes a terminal when the administrator session expires', async () => {
    mockFetch(response(ready), response(closed))
    render(<UserTerminalGate>{content}</UserTerminalGate>)
    await screen.findByText('User sign-in and private terminal')
    act(() => window.dispatchEvent(new Event('focus')))
    await waitFor(() => expect(screen.queryByText('User sign-in and private terminal')).not.toBeInTheDocument())
  })

  it('fails closed during a readiness-service outage', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('network down')))
    render(<UserTerminalGate>{content}</UserTerminalGate>)
    expect(await screen.findByRole('alert')).toHaveTextContent('Cannot verify the administrator connection.')
    expect(screen.queryByText('User sign-in and private terminal')).not.toBeInTheDocument()
  })

  it('cannot reopen from a stale successful check after a close event', async () => {
    const fetch = mockFetch(response(ready))
    render(<UserTerminalGate>{content}</UserTerminalGate>)
    await screen.findByText('User sign-in and private terminal')
    let resolveStale
    fetch.mockImplementationOnce(() => new Promise((resolve) => { resolveStale = resolve }))
    act(() => window.dispatchEvent(new Event('focus')))
    act(() => window.dispatchEvent(new CustomEvent('myalgo:market-closed')))
    await act(async () => resolveStale(await response(ready)))
    expect(screen.queryByText('User sign-in and private terminal')).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Terminal access is paused' })).toBeInTheDocument()
  })
})
