import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import SiteRoot from './SiteRoot.jsx'

afterEach(() => {
  window.history.replaceState({}, '', '/')
  localStorage.clear()
  vi.unstubAllGlobals()
})

describe('shared site ticker', () => {
  it('renders one public ticker above the About page header without requiring sign-in', async () => {
    window.history.replaceState({}, '', '/about')
    const fetch = vi.fn().mockResolvedValue({ ok: true, json: async () => ({
      state: 'live', indices: [{ symbol: 'NIFTY 50', label: 'Nifty', last_price: 25000, change_pct: 0.8 }],
      gainers: [], losers: [], fetched_at: '2026-11-13T10:30:00+05:30',
    }) })
    vi.stubGlobal('fetch', fetch)
    const { container } = render(<SiteRoot />)
    expect(await screen.findByRole('heading', { name: /The market never sleeps/ })).toBeInTheDocument()
    expect(await screen.findByText('LIVE SNAPSHOT')).toBeInTheDocument()
    const ticker = document.querySelector('.market-ticker')
    expect(document.querySelectorAll('.market-ticker')).toHaveLength(1)
    expect(container.firstElementChild).toBe(ticker)
    expect(ticker.nextElementSibling).toHaveClass('about-shell')
    expect(screen.queryByRole('button', { name: /account menu/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('menu', { name: 'Account menu' })).not.toBeInTheDocument()
    expect(fetch).toHaveBeenCalledWith('/api/public/market-ticker', expect.objectContaining({ cache: 'no-store', credentials: 'omit' }))
  })

  it('does not render an account avatar or menu on the signed-out sign-in page', () => {
    window.history.replaceState({}, '', '/')
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({ connected: false }) }))
    render(<SiteRoot />)
    expect(document.querySelector('.terminal-profile-trigger')).not.toBeInTheDocument()
    expect(document.querySelector('[role="menu"][aria-label="Account menu"]')).not.toBeInTheDocument()
  })
})
