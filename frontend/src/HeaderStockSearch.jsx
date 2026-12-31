import { useEffect, useId, useRef, useState } from 'react'
import StockName from './StockName.jsx'
import { StockBuyButton } from './StockActions.jsx'

export default function HeaderStockSearch({ stocks, loading, onDetail, onBuy }) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const root = useRef(null), input = useRef(null), trigger = useRef(null)
  const panelId = useId()
  const term = query.trim().toLowerCase()
  const matches = term ? stocks.filter((stock) => `${stock.symbol} ${stock.company_name}`.toLowerCase().includes(term))
    .sort((a, b) => Number(b.symbol.toLowerCase().startsWith(term)) - Number(a.symbol.toLowerCase().startsWith(term)) || a.symbol.localeCompare(b.symbol)) : []
  function close() { setOpen(false); setQuery(''); trigger.current?.focus() }
  useEffect(() => {
    if (!open) return
    input.current?.focus()
    function outside(event) { if (!root.current?.contains(event.target)) { setOpen(false); setQuery('') } }
    document.addEventListener('pointerdown', outside)
    return () => document.removeEventListener('pointerdown', outside)
  }, [open])
  function choose(stock) { close(); onDetail(stock.symbol) }
  function keys(event) {
    if (event.key === 'Escape') { event.preventDefault(); close(); return }
    if (!['ArrowDown', 'ArrowUp'].includes(event.key)) return
    const items = [input.current, ...root.current.querySelectorAll('.workspace-search-results button')].filter(Boolean)
    const index = items.indexOf(document.activeElement)
    event.preventDefault()
    items[(index + (event.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length]?.focus()
  }
  return <div className="workspace-stock-search" ref={root} onKeyDown={keys}>
    <button type="button" className="workspace-search-trigger" ref={trigger} aria-label="Search stocks" title="Search stocks" aria-expanded={open} aria-controls={panelId} onClick={() => open ? close() : setOpen(true)}>
      <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5" /><path d="m16 16 5 5" /></svg>
    </button>
    {open && <section className="workspace-stock-search-panel" id={panelId} role="dialog" aria-label="Stock search">
      <div className="workspace-search-field"><input type="search" ref={input} aria-label="Search stock name or symbol" placeholder="Search stocks…" value={query} autoComplete="off"
        onChange={(event) => setQuery(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter') { event.preventDefault(); if (matches[0]) choose(matches[0]) } }} />
        <button type="button" className="workspace-search-close" aria-label="Close stock search" onClick={close}>✕</button></div>
      <div className="workspace-search-status" role="status">{loading ? 'Loading stocks…' : !term ? 'Type a name or symbol' : !matches.length ? 'No matching stocks' : `${matches.length} ${matches.length === 1 ? 'match' : 'matches'}`}</div>
      {!!matches.length && <ul className="workspace-search-results">{matches.slice(0, 8).map((stock) => <li key={stock.symbol}>
        <button type="button" className="workspace-search-stock" onClick={() => choose(stock)}><StockName symbol={stock.symbol} companyName={stock.company_name} isin={stock.isin} />
          {stock.quote?.last_price != null && <small>₹{new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 }).format(stock.quote.last_price)}</small>}</button>
        <StockBuyButton symbol={stock.symbol} stock={stock} onBuy={(value) => { close(); onBuy(value) }} />
      </li>)}</ul>}
    </section>}
  </div>
}
