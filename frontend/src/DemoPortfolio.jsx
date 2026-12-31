import DismissibleNotice from './DismissibleNotice.jsx'
import InfoDisclosure from './InfoDisclosure.jsx'
import PortfolioReturnChart from './PortfolioReturnChart.jsx'
import { riskStopLoss } from './tradeStops.js'
import TradeStatus from './TradeStatus.jsx'
import { useEffect, useId, useRef, useState } from 'react'
import StockName from './StockName.jsx'
import { StockBuyButton } from './StockActions.jsx'
import StockLogo from './StockLogo.jsx'
import { formatReturnPercent, returnPercent } from './tradeReturns.js'
import './history.css'
import './demo-portfolio.css'

const currency = (value) => value == null ? '—' : new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 2 }).format(value)
const when = (value) => value ? new Date(value.length === 10 ? `${value}T12:00:00+05:30` : value).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' }) : 'Time unavailable'
const tone = (value) => value == null || value === 0 ? '' : value < 0 ? 'negative' : 'positive'
const days = (value) => value == null || !Number.isFinite(value) ? '—'
  : `${new Intl.NumberFormat('en-IN', { maximumFractionDigits: 1 }).format(value)} ${value === 1 ? 'day' : 'days'}`

function PriceDistance({ price, entry }) {
  const value = price == null || price === '' ? null : returnPercent(Number(price) - entry, entry)
  if (value == null) return null
  return <span className={`demo-level-percentage ${tone(value)}`} aria-label={`${formatReturnPercent(value)} from entry`}>
    {formatReturnPercent(value)}
  </span>
}

function PriceLevel({ price, entry }) {
  return <span className="demo-price-level"><span>{currency(price)}</span><PriceDistance price={price} entry={entry} /></span>
}

function TradeField({ label, children }) {
  return <div data-label={label}><dt>{label}</dt><dd>{children}</dd></div>
}

function PortfolioTradeCard({ order, kind, description, summary, action, children }) {
  const [expanded, setExpanded] = useState(false)
  const detailsId = useId()
  return <article className="demo-trade-card" aria-label={`${order.symbol} ${kind}`}>
    <div className="demo-trade-heading">
      <StockName buyable symbol={order.symbol} companyName={order.company_name} />
      <span className="demo-trade-summary">{summary}</span>
      <button type="button" className="demo-trade-toggle" aria-expanded={expanded} aria-controls={detailsId}
        aria-label={`${expanded ? 'Collapse' : 'Expand'} ${kind} ${order.symbol}`}
        title={expanded ? 'Hide trade details' : 'Show trade details'} onClick={() => setExpanded((value) => !value)}>
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><path d="m6 9 6 6 6-6" /></svg>
      </button>
    </div>
    <div id={detailsId} hidden={!expanded}>
      {expanded && <>
        {description && <p className="demo-trade-description">{description}</p>}
        <dl className="demo-trade-facts">{children}</dl>
        {action && <div className="demo-trade-footer">{action}</div>}
      </>}
    </div>
  </article>
}

export function DemoPurchaseDialog({ stocks, initialStock, request, onClose, onPurchased }) {
  const [symbol, setSymbol] = useState(initialStock?.symbol || '')
  const [query, setQuery] = useState('')
  const [searchOpen, setSearchOpen] = useState(false)
  const searchInput = useRef(null), searchButton = useRef(null)
  const searchId = useId(), stockId = useId()
  const [quantity, setQuantity] = useState('1')
  const [orderType, setOrderType] = useState('market')
  const [limitPrice, setLimitPrice] = useState('')
  const [target, setTarget] = useState('')
  const [stop, setStop] = useState('')
  const [breakEven, setBreakEven] = useState(true)
  const [extendTarget, setExtendTarget] = useState(true)
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const dialog = useRef(null), firstInput = useRef(null), submitting = useRef(false)
  const orderId = useRef(crypto.randomUUID())
  const stock = stocks.find((item) => item.symbol === symbol) || (initialStock?.symbol === symbol ? initialStock : null)
  const quote = stock?.quote?.last_price
  const anchor = orderType === 'limit' ? Number(limitPrice) : quote
  const cost = Number(quantity) * anchor
  const valid = symbol && quote > 0 && Number.isInteger(Number(quantity)) && Number(quantity) > 0 && anchor > 0 && Number(stop) > 0 && Number(stop) < anchor && Number(target) > anchor

  useEffect(() => { if (searchOpen) searchInput.current?.focus() }, [searchOpen])

  useEffect(() => {
    const price = stock?.quote?.last_price
    const signal = stock?.signal
    setLimitPrice(price > 0 ? String(price) : '')
    setStop(price > 0 ? String(signal?.stop_loss > 0 && signal.stop_loss < price ? signal.stop_loss : Math.round(price * .95 * 100) / 100) : '')
    setTarget(price > 0 ? String(signal?.initial_target > price ? signal.initial_target : signal?.target > price ? signal.target : Math.round(price * 1.1 * 100) / 100) : '')
  }, [symbol])

  useEffect(() => {
    const previous = document.activeElement
    firstInput.current?.focus()
    const overflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    function keys(event) {
      if (event.key === 'Escape' && !submitting.current) onClose()
      if (event.key !== 'Tab') return
      const items = [...dialog.current.querySelectorAll('button:not(:disabled), input:not(:disabled), select:not(:disabled)')].filter((item) => item.getClientRects().length)
      const first = items[0], last = items.at(-1)
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus() }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus() }
    }
    document.addEventListener('keydown', keys)
    return () => { document.body.style.overflow = overflow; document.removeEventListener('keydown', keys); previous?.focus() }
  }, [request, onClose])

  function changed(setter, value) { orderId.current = crypto.randomUUID(); setter(value); setError('') }
  async function purchase(event) {
    event.preventDefault()
    if (!valid || submitting.current) return
    submitting.current = true; setSaving(true); setError('')
    try {
      const data = await request('/api/demo-portfolio/orders', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({
        symbol, quantity: Number(quantity), order_type: orderType, limit_price: orderType === 'limit' ? Number(limitPrice) : null,
        target_price: Number(target), stop_loss: Number(stop), breakeven_at_half_target: breakEven,
        target_shift_after_first_target: extendTarget, client_order_id: orderId.current,
      }) })
      onPurchased(data)
    } catch (err) { setError(err.message) }
    finally { submitting.current = false; setSaving(false) }
  }
  const choices = stocks.filter((item) => `${item.symbol} ${item.company_name}`.toLowerCase().includes(query.toLowerCase()))
  return <div className="demo-dialog-scrim" onMouseDown={(event) => { if (event.target === event.currentTarget && !saving) onClose() }}>
    <section className="demo-order-dialog history-panel" role="dialog" aria-modal="true" aria-labelledby="demo-buy-title" ref={dialog}>
      <div className="demo-dialog-heading"><div><span className="t-eyebrow">PAPER TRADING</span><h2 id="demo-buy-title">Buy a stock</h2><p>Plan your entry, target and stop loss.</p></div><button type="button" className="t-button" onClick={onClose} disabled={saving} aria-label="Close purchase window">✕</button></div>
      <form onSubmit={purchase}>
        <fieldset disabled={saving} className="demo-order-fields">
          <div className="demo-full-width demo-stock-picker"><label htmlFor={stockId}>Stock</label><div className="demo-stock-selection"><span className="stock-select-with-logo">{symbol && <StockLogo symbol={symbol} isin={stock?.isin} />}<select id={stockId} ref={firstInput} aria-label="Stock to buy" required value={symbol} onChange={(event) => changed(setSymbol, event.target.value)}><option value="">Choose a stock</option>{symbol && !choices.some((item) => item.symbol === symbol) && <option value={symbol}>{symbol}</option>}{choices.map((item) => <option key={item.symbol} value={item.symbol}>{item.symbol} · {item.company_name}</option>)}</select></span><button type="button" ref={searchButton} className="demo-stock-search-button" aria-label={searchOpen ? 'Close stock search' : 'Find a stock'} title={searchOpen ? 'Close stock search' : 'Find a stock'} aria-expanded={searchOpen} aria-controls={searchId} onClick={() => { setSearchOpen((open) => !open); if (searchOpen) { setQuery(''); firstInput.current?.focus() } }}><svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true">{searchOpen ? <path d="m6 6 12 12M6 18 18 6" /> : <><circle cx="10.5" cy="10.5" r="6.5" /><path d="m16 16 5 5" /></>}</svg></button></div></div>
          {searchOpen && <label className="demo-full-width demo-stock-search" htmlFor={searchId}>Find a stock<input id={searchId} type="search" aria-label="Find a demo stock" placeholder="Search symbol or company" value={query} onChange={(event) => setQuery(event.target.value)} ref={searchInput} onKeyDown={(event) => { if (event.key === 'Escape') { event.stopPropagation(); setSearchOpen(false); setQuery(''); searchButton.current?.focus() } }} /></label>}
          <fieldset className="demo-order-type demo-full-width"><legend>Order type</legend><label><input type="radio" name="demo-order-type" value="market" checked={orderType === 'market'} onChange={() => changed(setOrderType, 'market')} />Market</label><label><input type="radio" name="demo-order-type" value="limit" checked={orderType === 'limit'} onChange={() => changed(setOrderType, 'limit')} />Limit</label></fieldset>
          <label>Quantity<input aria-label="Quantity" type="number" min="1" max="1000000" step="1" required value={quantity} onChange={(event) => changed(setQuantity, event.target.value)} /></label>
          {orderType === 'limit' ? <label>Limit price (₹)<input type="number" min="0.01" step="0.01" required value={limitPrice} onChange={(event) => changed(setLimitPrice, event.target.value)} /></label> : <div className="demo-market-price"><span>Saved market price</span><strong>{currency(quote)}</strong><small>{when(stock?.quote?.as_of)}</small></div>}
          <label>Target price (₹)<input aria-label="Target price (₹)" type="number" min="0.01" step="0.01" required value={target} onChange={(event) => changed(setTarget, event.target.value)} /><PriceDistance price={target} entry={anchor} /></label>
          <label>Stop loss (₹)<input aria-label="Stop loss (₹)" type="number" min="0.01" step="0.01" required value={stop} onChange={(event) => changed(setStop, event.target.value)} /><PriceDistance price={stop} entry={anchor} /></label>
          <div className="demo-trade-management demo-full-width"><label><input type="checkbox" checked={breakEven} onChange={(event) => changed(setBreakEven, event.target.checked)} />Move stop to entry halfway to target</label><label><input type="checkbox" checked={extendTarget} onChange={(event) => changed(setExtendTarget, event.target.checked)} />Extend target at 80% of the original target</label><small>Uses an eligible saved higher target or 2R. After the original target is reached, a return to it closes the position.</small></div>
        </fieldset>
        <div className="demo-cost"><span>Estimated order value<strong>{Number.isFinite(cost) && cost > 0 ? currency(cost) : '—'}</strong></span></div>
        {symbol && quote > 0 && !valid && <p className="demo-validation">Enter a whole-number quantity, a stop below the buy price and a target above it.</p>}
        {symbol && !(quote > 0) && <p className="demo-validation">Refresh market data to get a saved price for this stock.</p>}
        {error && <DismissibleNotice><p className="t-alert" role="alert">{error}</p></DismissibleNotice>}
        <InfoDisclosure title="How orders work"><p className="demo-execution-note">Simulated orders use saved price snapshots. A limit buy waits for an observed price at or below your limit. Orders and exits are checked while Demo portfolio is open. Demo trades use zero fees and slippage.</p></InfoDisclosure>
        <div className="demo-dialog-actions"><button type="button" className="t-button" disabled={saving} onClick={onClose}>Cancel</button><button type="submit" className="stock-buy-button" disabled={!valid || saving}>{saving ? 'Placing demo order…' : orderType === 'limit' ? 'Place demo limit buy' : 'Place demo buy'}</button></div>
      </form>
    </section>
  </div>
}

export default function DemoPortfolio({ request, onBuy, initialPortfolio }) {
  const [portfolio, setPortfolio] = useState(initialPortfolio || null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const active = useRef(true), updating = useRef(false)
  useEffect(() => {
    active.current = true
    request('/api/demo-portfolio').then((value) => { if (active.current) setPortfolio(value) }).catch((err) => { if (active.current) setError(err.message) })
    const timer = setInterval(() => refresh('/api/demo-portfolio/sync'), 15000)
    return () => { active.current = false; clearInterval(timer) }
  }, [request])
  useEffect(() => { if (initialPortfolio) setPortfolio(initialPortfolio) }, [initialPortfolio])
  async function refresh(path = '/api/demo-portfolio/refresh') {
    if (updating.current) return
    updating.current = true; setBusy(true); setError('')
    try { const value = await request(path, { method: path === '/api/demo-portfolio' ? 'GET' : 'POST' }); if (active.current) { setPortfolio(value); setError('') } }
    catch (err) { if (active.current) setError(err.message) }
    finally { updating.current = false; if (active.current) setBusy(false) }
  }
  const open = portfolio?.orders.filter((item) => item.status === 'open') || []
  const pending = portfolio?.orders.filter((item) => item.status === 'pending') || []
  const history = portfolio?.orders.filter((item) => ['closed', 'cancelled'].includes(item.status)) || []
  const metrics = portfolio ? [
    ['Holdings value', currency(portfolio.holdings_value)],
    ['Entry value', currency(portfolio.invested_value)],
    ['Open return', formatReturnPercent(portfolio.unrealized_return_pct), tone(portfolio.unrealized_return_pct)],
    ['Closed return', formatReturnPercent(portfolio.realized_return_pct), tone(portfolio.realized_return_pct)],
    ['Avg hold / trade', days(portfolio.average_holding_days)],
    ['Total holding days', days(portfolio.total_holding_days)],
  ] : []
  return <div className="demo-portfolio">
    <div className="terminal-title-row"><div><span className="t-eyebrow">YOUR WORKSPACE · PAPER TRADING</span><h1>Demo portfolio<span className="heading-dot">.</span></h1></div><div className="terminal-actions"><button className="t-button" onClick={() => refresh()} disabled={busy || (portfolio && !portfolio.orders.some((order) => ['open', 'pending'].includes(order.status)))}>{busy ? 'Updating…' : 'Refresh prices'}</button><StockBuyButton onBuy={onBuy}>＋ Buy</StockBuyButton></div></div>
    <InfoDisclosure title="Portfolio details"><p className="demo-execution-note">Your demo portfolio is private to your account. Refresh prices fetches the latest available quotes from Kite for your holdings and pending orders. Pending orders and protective exits are checked every 15 seconds while this page is open. Quotes may be delayed or show the last traded price when the market is closed.</p><p className="demo-execution-note">Holding periods count calendar days in India from the actual fill: open trades through today, closed trades through their exit. Same-day trades count as zero days. The average and total include all filled trades; overlapping trades count separately. Pending and cancelled orders are excluded. Target and stop percentages are measured from entry (or the limit price for pending buys); a break-even stop shows 0%.</p></InfoDisclosure>
    {portfolio?.prices_refreshed_at && <p className="history-quiet" role="status">Prices refreshed {when(portfolio.prices_refreshed_at)}</p>}
    {error && <DismissibleNotice><div className="t-alert" role="alert">{error}<button onClick={() => refresh(portfolio ? '/api/demo-portfolio/refresh' : '/api/demo-portfolio')}>Retry</button></div></DismissibleNotice>}
    {!portfolio ? <div className="history-panel t-empty" role="status">Loading your demo portfolio…</div> : <>
      <div className="history-metrics demo-summary">{metrics.map(([label, value, color]) => <article key={label}><span>{label}</span><strong className={color}>{value}</strong></article>)}</div>
      <section className="history-panel demo-trades-section" aria-labelledby="demo-holdings-title">
        <div className="history-panel-heading"><h2 id="demo-holdings-title">Holdings <span className="heading-count">{open.length}</span></h2></div>
        {!open.length ? <div className="t-empty"><strong>Your first practice trade starts here.</strong><p>Choose Buy to set an entry plan for a stock.</p><StockBuyButton onBuy={onBuy}>Buy your first stock</StockBuyButton></div> : <div className="demo-trade-list">
          {open.map((order) => {
            const value = (order.mark_price - order.entry_price) / order.entry_price * 100
            return <PortfolioTradeCard key={order.id} order={order} kind="holding"
              description={order.target_shift_activated ? 'Extended · original-target return exit' : order.breakeven_activated ? 'Break-even active' : 'Initial plan'}
              summary={<span className={tone(value)}>{formatReturnPercent(value)}</span>}
              action={<button className="history-text-button" disabled={busy} onClick={() => refresh(`/api/demo-portfolio/positions/${order.id}/close`)} aria-label={`Close demo position ${order.symbol}`}>Close position</button>}>
              <TradeField label="Quantity">{order.quantity}</TradeField>
              <TradeField label="Entry">{currency(order.entry_price)}</TradeField>
              <TradeField label="Stop loss"><PriceLevel price={riskStopLoss(order)} entry={order.entry_price} /></TradeField>
              <TradeField label="Target"><PriceLevel price={order.effective_target ?? order.target_price} entry={order.entry_price} /></TradeField>
              <TradeField label="Last price">{currency(order.mark_price)}<small>{when(order.quote_as_of)}</small></TradeField>
              <TradeField label="Return %"><span className={tone(value)}>{formatReturnPercent(value)}</span></TradeField>
              <TradeField label="Holding days">{days(order.holding_days)}</TradeField>
            </PortfolioTradeCard>
          })}
        </div>}
      </section>
      <section className="history-panel demo-trades-section" aria-labelledby="demo-pending-title">
        <div className="history-panel-heading"><div><h2 id="demo-pending-title">Pending limit buys <span className="heading-count">{pending.length}</span></h2><p>Orders wait for a saved price at or below your limit.</p></div></div>
        {!pending.length ? <p className="history-quiet">No pending orders.</p> : <div className="demo-trade-list">{pending.map((order) => <PortfolioTradeCard key={order.id} order={order} kind="pending order"
          summary={`Limit buy · ${currency(order.limit_price)}`}
          action={<button className="history-text-button" disabled={busy} onClick={() => refresh(`/api/demo-portfolio/orders/${order.id}/cancel`)} aria-label={`Cancel demo order ${order.symbol}`}>Cancel order</button>}>
          <TradeField label="Quantity">{order.quantity}</TradeField>
          <TradeField label="Limit price">{currency(order.limit_price)}</TradeField>
          <TradeField label="Stop loss"><PriceLevel price={order.stop_loss} entry={order.limit_price} /></TradeField>
          <TradeField label="Target"><PriceLevel price={order.target_price} entry={order.limit_price} /></TradeField>
          <TradeField label="Order value">{currency(order.limit_price * order.quantity)}</TradeField>
        </PortfolioTradeCard>)}</div>}
      </section>
      <section className="history-panel demo-trades-section" aria-labelledby="demo-history-title">
        <div className="history-panel-heading"><h2 id="demo-history-title">Order history <span className="heading-count">{history.length}</span></h2></div>
        {!history.length ? <p className="history-quiet">No completed or cancelled orders yet.</p> : <div className="demo-trade-list">{history.map((order) => <PortfolioTradeCard key={order.id} order={order}
          kind={order.status === 'cancelled' ? 'cancelled order' : 'completed trade'}
          summary={order.status === 'cancelled' ? 'Cancelled' : <><span className={tone(order.return_pct)}>{formatReturnPercent(order.return_pct)}</span><TradeStatus trade={order} /></>}>
          <TradeField label="Quantity">{order.quantity}</TradeField>
          <TradeField label="Order">{order.order_type}</TradeField>
          <TradeField label="Entry / exit">{currency(order.entry_price)}<small>{currency(order.exit_price)}</small></TradeField>
          <TradeField label="Holding days">{days(order.holding_days)}</TradeField>
          <TradeField label="Return %"><span className={tone(order.return_pct)}>{formatReturnPercent(order.return_pct)}</span></TradeField>
          <TradeField label="Outcome">{order.status === 'cancelled' ? order.reason : <TradeStatus trade={order} />}<small>{when(order.closed_at || order.created_at)}</small></TradeField>
        </PortfolioTradeCard>)}</div>}
      </section>
      <PortfolioReturnChart portfolio={portfolio} />
    </>}
  </div>
}
