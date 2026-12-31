import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import StockLogo from './StockLogo.jsx'

let observers

beforeEach(() => {
  vi.unstubAllGlobals()
  observers = []
  vi.stubGlobal('IntersectionObserver', class {
    constructor(callback) { this.callback = callback; observers.push(this) }
    observe() {}
    disconnect() {}
    intersect() { this.callback([{ isIntersecting: true }]) }
  })
})

describe('stock logo marks', () => {
  it('keeps the stable initials fallback until the lazy, same-origin image loads', async () => {
    const fetch = vi.fn()
    vi.stubGlobal('fetch', fetch)
    const { container } = render(<StockLogo symbol="AAA" isin="INE466L01038" />)

    expect(screen.getByText('AA')).toBeInTheDocument()
    expect(container.querySelector('.stock-avatar-logo')).not.toBeInTheDocument()
    observers[0].intersect()
    await waitFor(() => expect(container.querySelector('.stock-avatar-logo')).toBeInTheDocument())
    const logo = container.querySelector('.stock-avatar-logo')
    expect(logo).toHaveAttribute('src', '/api/terminal/company-logo/INE466L01038')
    expect(logo).toHaveAttribute('loading', 'lazy')
    expect(fetch).not.toHaveBeenCalled()

    fireEvent.error(logo)
    expect(screen.getByText('AA')).toBeInTheDocument()
  })

  it('keeps initials for an unsupported ISIN or a lookup error', async () => {
    const fetch = vi.fn()
    vi.stubGlobal('fetch', fetch)
    const { container, rerender } = render(<StockLogo symbol="BBB" isin="INE000000001" />)
    expect(screen.getByText('BB')).toBeInTheDocument()
    observers[0].intersect()
    await waitFor(() => expect(container.querySelector('.stock-avatar-logo')).toBeInTheDocument())
    fireEvent.error(container.querySelector('.stock-avatar-logo'))
    expect(screen.getByText('BB')).toBeInTheDocument()

    rerender(<StockLogo symbol="CCC" isin="invalid" />)
    expect(screen.getByText('CC')).toBeInTheDocument()
    expect(fetch).not.toHaveBeenCalled()
  })
  it('resolves stock symbols in saved reports without an ISIN and recovers when the stock changes', async () => {
    const { container, rerender } = render(<StockLogo symbol="GVT&D" />)
    observers[0].intersect()
    await waitFor(() => expect(container.querySelector('img')).toHaveAttribute('src', '/api/terminal/company-logo/by-symbol/GVT%26D'))
    fireEvent.error(container.querySelector('img'))
    expect(screen.getByText('GV')).toBeInTheDocument()
    rerender(<StockLogo symbol="AMBER" />)
    await waitFor(() => expect(container.querySelector('img')).toHaveAttribute('src', '/api/terminal/company-logo/by-symbol/AMBER'))
  })

})
