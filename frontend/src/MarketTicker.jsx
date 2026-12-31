import { useEffect, useMemo, useState } from 'react'
import './market-ticker.css'
import StockLogo from './StockLogo.jsx'

const price = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 })
const percent = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2, signDisplay: 'always' })

function timeLabel(value) {
  if (!value) return 'time unavailable'
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return 'time unavailable'
  return new Intl.DateTimeFormat('en-IN', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit' }).format(parsed)
}

function QuoteItem({ item, index = false }) {
  const change = typeof item.change_pct === 'number' && Number.isFinite(item.change_pct) ? item.change_pct : null
  return <span className={`market-ticker-item ${index ? 'is-index' : ''}`} title={item.as_of ? `Quote time: ${timeLabel(item.as_of)}` : undefined}>
    {!index && <StockLogo symbol={item.symbol} isin={item.isin} />}<span className="market-ticker-symbol">{item.label || item.symbol}</span>
    <strong>{typeof item.last_price === 'number' && Number.isFinite(item.last_price) ? `₹${price.format(item.last_price)}` : '—'}</strong>
    <span className={`market-ticker-change ${change == null ? 'is-unavailable' : change >= 0 ? 'positive' : 'negative'}`}>{change == null ? '—' : `${percent.format(change)}%`}</span>
  </span>
}

function itemsFor(data) {
  const groups = [
    ...(Array.isArray(data?.indices) && data.indices.length ? [{ label: 'INDICES', items: data.indices, index: true }] : []),
    ...(Array.isArray(data?.gainers) && data.gainers.length ? [{ label: 'GAINERS', items: data.gainers }] : []),
    ...(Array.isArray(data?.losers) && data.losers.length ? [{ label: 'LOSERS', items: data.losers }] : []),
  ]
  return groups
}

export default function MarketTicker({ request, className = '' }) {
  const [data, setData] = useState(null)
  const [paused, setPaused] = useState(false)
  const [checking, setChecking] = useState(true)
  const groups = useMemo(() => itemsFor(data), [data])

  useEffect(() => {
    let active = true
    let controller
    async function update() {
      controller?.abort()
      controller = new AbortController()
      try {
        let next
        if (request) {
          next = await request('/api/public/market-ticker', { signal: controller.signal })
        } else {
          const response = await fetch('/api/public/market-ticker', { cache: 'no-store', credentials: 'omit', signal: controller.signal })
          next = await response.json()
          if (!response.ok) throw new Error(next.detail || 'Market quotes are unavailable.')
        }
        if (active) setData(next)
      } catch (error) {
        if (active && error.name !== 'AbortError') {
          setData((current) => current ? { ...current, state: 'stale', message: error.message || 'The latest Kite refresh could not be reached.' } : { state: error.code === 'market_closed' ? 'closed' : 'unavailable', indices: [], gainers: [], losers: [], message: error.message || 'Kite market quotes are unavailable.' })
        }
      } finally {
        if (active) setChecking(false)
      }
    }
    update()
    const timer = window.setInterval(update, 60_000)
    return () => { active = false; controller?.abort(); window.clearInterval(timer) }
  }, [request])

  const status = data?.state || (checking ? 'checking' : 'unavailable')
  const statusLabel = status === 'live' ? 'LIVE SNAPSHOT' : status === 'closed' ? 'MARKET CLOSED' : status === 'stale' ? 'STALE QUOTES' : status === 'checking' ? 'CHECKING QUOTES' : 'QUOTES UNAVAILABLE'
  const quoteSummary = groups.length ? groups.map((group) => `${group.label}: ${group.items.map((item) => `${item.label || item.symbol} ${typeof item.last_price === 'number' ? `₹${price.format(item.last_price)}` : 'unavailable'}${typeof item.change_pct === 'number' ? `, ${percent.format(item.change_pct)} percent` : ''}`).join('; ')}`).join('. ') : data?.message || 'No quote values are available.'
  const content = groups.length ? groups.map((group) => <span className="market-ticker-group" key={group.label}><span className="market-ticker-group-label">{group.label}</span>{group.items.map((item) => <QuoteItem key={`${group.label}-${item.symbol}`} item={item} index={group.index} />)}</span>) : <span className="market-ticker-empty">{data?.message || (checking ? 'Checking Kite quotes…' : 'Kite market quotes unavailable')}</span>

  return <section className={`market-ticker market-ticker-${status} ${groups.length ? 'has-quotes' : ''} ${className}`.trim()} aria-label="Market ticker">
    <div className="market-ticker-heading"><span className="market-ticker-live-dot" aria-hidden="true" /><span className="market-ticker-state">{statusLabel}</span></div>
    <div className={`market-ticker-viewport ${paused ? 'is-paused' : ''}`}>
      <div className="market-ticker-track" aria-hidden="true"><div className="market-ticker-content">{content}</div>{groups.length > 0 && <div className="market-ticker-content market-ticker-copy">{content}</div>}</div>
      <span className="market-ticker-sr-only">{statusLabel}. {quoteSummary}.</span>
    </div>
    <span className="market-ticker-updated">{data?.fetched_at ? `Updated ${timeLabel(data.fetched_at)}` : '—'}</span>
    <button className="market-ticker-pause" type="button" aria-label={paused ? 'Resume market ticker motion' : 'Pause market ticker motion'} onClick={() => setPaused((value) => !value)}>{paused ? 'Play' : 'Pause'}</button>
  </section>
}
