import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import MarketTicker from './MarketTicker.jsx'

beforeEach(() => { vi.unstubAllGlobals() })

describe('MarketTicker', () => {
  it('renders live Kite index and mover quotes with a pause control', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({
      state: 'live', source: 'kite_quote', fetched_at: '2026-11-12T10:30:00+05:30',
      indices: [{ symbol: 'NIFTY 50', label: 'Nifty', last_price: 25000, change_pct: 0.81, as_of: '2026-11-12T10:29:58+05:30' },
        { symbol: 'SENSEX', label: 'Sensex', last_price: 82000, change_pct: 0.61, as_of: '2026-11-12T10:29:58+05:30' },
        { symbol: 'NIFTY BANK', label: 'Bank Nifty', last_price: 55000, change_pct: 0.92, as_of: '2026-11-12T10:29:58+05:30' }],
      gainers: [{ symbol: 'AAA', label: 'AAA', last_price: 105, change_pct: 5, as_of: '2026-11-12T10:29:58+05:30' }],
      losers: [{ symbol: 'BBB', label: 'BBB', last_price: 90, change_pct: -10, as_of: '2026-11-12T10:29:58+05:30' }],
    }) }))
    render(<MarketTicker />)
    expect(await screen.findByText('LIVE SNAPSHOT')).toBeInTheDocument()
    expect(fetch).toHaveBeenCalledWith('/api/public/market-ticker', expect.objectContaining({ cache: 'no-store', credentials: 'omit' }))
    expect(screen.getAllByText('Nifty')).toHaveLength(2)
    expect(screen.getAllByText('Sensex')).toHaveLength(2)
    expect(screen.getAllByText('Bank Nifty')).toHaveLength(2)
    expect(screen.getAllByText('AAA')).toHaveLength(2)
    expect(screen.getAllByText('BBB')).toHaveLength(2)

    const pause = screen.getByRole('button', { name: 'Pause market ticker motion' })
    await userEvent.click(pause)
    expect(screen.getByRole('button', { name: 'Resume market ticker motion' })).toBeInTheDocument()
    expect(document.querySelector('.market-ticker-viewport')).toHaveClass('is-paused')
  })

  it('shows unavailable state without inventing market values', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({ state: 'unavailable', message: 'Kite market quotes are unavailable.', indices: [], gainers: [], losers: [] }) }))
    render(<MarketTicker />)
    expect(await screen.findByText('QUOTES UNAVAILABLE')).toBeInTheDocument()
    expect(screen.getByText('Kite market quotes are unavailable.')).toBeInTheDocument()
    expect(screen.queryByText(/₹\d/)).not.toBeInTheDocument()
  })
})
