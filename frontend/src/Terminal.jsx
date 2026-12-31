import DismissibleNotice from './DismissibleNotice.jsx'
import HeaderStockSearch from './HeaderStockSearch.jsx'
import { StockActionsContext, StockBuyButton } from './StockActions.jsx'
import { lazy, useCallback, useEffect, useId, useMemo, useRef, useState } from 'react'
import BrandLogo from './BrandLogo.jsx'
import InfoHelp from './InfoHelp.jsx'
import AsyncSection from './AsyncSection.jsx'
import DemoPortfolio, { DemoPurchaseDialog } from './DemoPortfolio.jsx'
import StockLogo from './StockLogo.jsx'
import StockName from './StockName.jsx'
import StrategyGuide from './StrategyGuide.jsx'
import AngelOneSettings from './AngelOneSettings.jsx'
import UserProfileDialog from './UserProfileDialog.jsx'
import LocalAccountDialog from './LocalAccountDialog.jsx'
import { AboutLink, CoffeeLink } from './AboutLink.jsx'
import { readApiJson } from './apiResponse.js'
import './terminal.css'
import './stock-search.css'
import './potential-left.css'

const HistoricalAnalysis = lazy(() => import('./HistoricalAnalysis.jsx'))

const money = (value) => value == null ? '—' : new Intl.NumberFormat('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(value)
const signedPercent = new Intl.NumberFormat('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2, signDisplay: 'always' })
const potentialLeft = (entry, target, latestPrice) => {
  if (typeof entry !== 'number' || !Number.isFinite(entry) || typeof target !== 'number' || !Number.isFinite(target) ||
      typeof latestPrice !== 'number' || !Number.isFinite(latestPrice) || latestPrice <= 0) return null
  const potentialRange = target - entry
  if (!Number.isFinite(potentialRange) || potentialRange <= 0) return null
  const value = ((target - latestPrice) / potentialRange) * 100
  return Number.isFinite(value) ? value : null
}
const formatPotentialLeft = (value) => value == null ? '—' : `${signedPercent.format(value)}%`
const shortDate = (value) => value ? new Date(value.slice(0, 10) + 'T12:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short' }) : '—'
const timestamp = (value) => value ? new Date(value).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Kolkata' }) : 'Not refreshed yet'
const setupName = (value = '') => value.includes('6.1') ? 'Resistance breakout' : value.includes('bullish retest') ? 'Bullish retest' : value.includes('6.3') ? 'Support breakout' : value.includes('6.2') ? 'Continuation breakout' : 'No signal'
const outcomeName = (value) => ({ unresolved: 'Unresolved', stop_touched: 'Stop touched', target_touched: 'Target touched', ambiguous: 'Ambiguous' })[value] || 'No signal'

async function baseRequest(path, options = {}) {
  let response
  try { response = await fetch(path, { cache: 'no-store', ...options }) }
  catch (error) { if (error.name === 'AbortError') throw error; throw new Error('Cannot reach Spicy Pips. Check your connection and retry.') }
  const data = await readApiJson(response)
  if (response.status === 401 && data.code === 'authentication_required') window.dispatchEvent(new Event('myalgo:admin-expired'))
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'The request could not be completed. Please retry.')
  return data
}

function Glyph({ type, size = 18 }) {
  const shapes = {
    grid: <><rect x="3" y="3" width="7" height="7" rx="1" /><rect x="14" y="3" width="7" height="7" rx="1" /><rect x="3" y="14" width="7" height="7" rx="1" /><rect x="14" y="14" width="7" height="7" rx="1" /></>,
    list: <><path d="M8 5h13M8 12h13M8 19h13M3 5h.01M3 12h.01M3 19h.01" /></>,
    star: <path d="m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2-5.6-3-5.6 3 1.1-6.2L3 9.6l6.2-.9L12 3Z" />,
    refresh: <><path d="M20 7v5h-5M4 17v-5h5" /><path d="M6 6a8 8 0 0 1 13 3M5 15a8 8 0 0 0 13 3" /></>,
    search: <><circle cx="10.5" cy="10.5" r="6.5" /><path d="m16 16 5 5" /></>,
    download: <><path d="M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5" /></>,
    settings: <><path d="M4 6h16M4 12h16M4 18h16" /><circle cx="8" cy="6" r="2" fill="currentColor" /><circle cx="16" cy="12" r="2" fill="currentColor" /><circle cx="10" cy="18" r="2" fill="currentColor" /></>,
    arrow: <path d="m8 4 8 8-8 8" />,
    close: <path d="m6 6 12 12M6 18 18 6" />,
    info: <><circle cx="12" cy="12" r="9" /><path d="M12 11v5m0-8h.01" /></>,
    alert: <><path d="m12 3 10 18H2L12 3Z" /><path d="M12 9v5m0 3h.01" /></>,
    chart: <><path d="M3 3v18h18M6 15l5-6 4 3 6-8" /></>,
    link: <><path d="m8 12 4-4m0 8 4-4M9 7l2-2a5 5 0 0 1 7 7l-2 2M8 10l-2 2a5 5 0 0 0 7 7l2-2" /></>,
    moon: <path d="M20.7 13A8.5 8.5 0 0 1 11 3.3 8.5 8.5 0 1 0 20.7 13Z" />,
    sun: <><circle cx="12" cy="12" r="4" /><path d="M12 2v2m0 16v2M4.93 4.93l1.42 1.42m11.3 11.3 1.42 1.42M2 12h2m16 0h2M4.93 19.07l1.42-1.42m11.3-11.3 1.42-1.42" /></>,
    logout: <><path d="M10 17l5-5-5-5m5 5H3" /><path d="M12 3h6a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-6" /></>,
  }
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{shapes[type]}</svg>
}

function readWatchlist() {
  try { const value = JSON.parse(localStorage.getItem('myalgo-watchlist') || '[]'); return Array.isArray(value) ? value.filter((v) => typeof v === 'string') : [] }
  catch { return [] }
}

function StockTable({ stocks, watchlist, onWatch: watch, onDetail: setDetail, summary, onBuy }) {
  return <div className="table-scroll"><table className="stocks-table">
    <thead><tr><th aria-label="Watchlist" /><th aria-label="STOCK"><span className="info-metric-label">STOCK<InfoHelp title="Stock">The short stock symbol identifies the company. Select the company name to see its chart and the reason it qualified.</InfoHelp></span></th><th aria-label="SIGNAL DATE"><span className="info-metric-label">SIGNAL DATE<InfoHelp title="Signal date">The trading day when the stock first passed the scan rules using that day’s completed prices. It is not a confirmed purchase date.</InfoHelp></span></th><th aria-label="ENTRY ₹"><span className="info-metric-label">ENTRY ₹<InfoHelp title="Entry reference">The signal day’s closing price is the starting reference for this price plan. Historical trade reports test buying at the next trading day’s opening price instead.</InfoHelp></span></th><th aria-label="STOP LOSS ₹"><span className="info-metric-label">STOP LOSS ₹<InfoHelp title="Stop loss">The planned exit level if the stock falls. For example, an entry at ₹100 and stop at ₹95 means ₹5 of planned risk per share. Sudden price jumps can cause a larger loss.</InfoHelp></span></th><th aria-label="TARGET ₹"><span className="info-metric-label">TARGET ₹<InfoHelp title="Target price">The price the plan aims to reach for a profit. A target is an objective; it is not a promise that the stock will reach it.</InfoHelp></span></th><th aria-label="LAST PRICE ₹"><span className="info-metric-label">LAST PRICE ₹<InfoHelp title="Last price">The most recent saved price observation from the last scan. It may be a market snapshot or a completed daily close, so it is not a live price.</InfoHelp></span></th><th aria-label="DAY %"><span className="info-metric-label">DAY %<InfoHelp title="Daily price change">The percentage change from the previous closing price to the saved latest price. It describes the stock price, not your profit on a trade.</InfoHelp></span></th><th aria-label="POTENTIAL LEFT %" title="Entry-to-target distance is 100%; shows the percentage remaining at the latest price. Below entry may exceed 100%; above target is negative."><span className="info-metric-label">POTENTIAL LEFT %<InfoHelp title="Potential left">How much of the original entry-to-target distance remains at the saved last price. If entry is ₹100, target ₹110 and last price ₹105, 50% remains. It can exceed 100% below entry or become negative above target. This is not a probability or a guaranteed return.</InfoHelp></span></th></tr></thead>
    <tbody>{stocks.map((stock) => {
      const potential = potentialLeft(stock.signal?.entry, stock.signal?.target, stock.quote?.last_price)
      return <tr key={stock.symbol}>
        <td><button className={`watch-button ${watchlist.includes(stock.symbol) ? 'is-watched' : ''}`} aria-label={`${watchlist.includes(stock.symbol) ? 'Unwatch' : 'Watch'} ${stock.symbol}`} onClick={() => watch(stock.symbol)}><Glyph type="star" size={16} /></button></td>
        <td><div className="stock-cell-main"><button className="stock-name-button" aria-label={`${stock.symbol} ${stock.company_name}`} onClick={() => setDetail(stock.symbol)}><StockLogo symbol={stock.symbol} isin={stock.isin} /><span><strong>{stock.symbol}</strong><small>{stock.company_name}</small>{stock.signal && <small className="mobile-signal-date signal-date">Signal {shortDate(stock.signal.signal_date)}</small>}</span></button>{onBuy && <StockBuyButton symbol={stock.symbol} stock={stock} onBuy={onBuy} />}</div></td>
        <td>{stock.signal ? <time dateTime={stock.signal.signal_date} className={`signal-date ${stock.signal.signal_date === summary.latest_session ? 'latest-date' : ''}`}>{shortDate(stock.signal.signal_date)}{stock.signal.signal_date === summary.latest_session && <small className="new-tag">NEW</small>}</time> : '—'}</td>
        <td className="numeric">{money(stock.signal?.entry)}</td>
        <td className="numeric">{money(stock.signal?.stop_loss)}</td>
        <td className="numeric">{money(stock.signal?.target)}</td>
        <td className="numeric" title={`Price observation: ${timestamp(stock.quote?.as_of)}`}>{money(stock.quote?.last_price)}<small className="price-source">{stock.quote?.source === 'kite_quote' ? 'Kite snapshot' : 'Daily close'}</small></td>
        <td className={`numeric ${(stock.quote?.change_pct ?? 0) >= 0 ? 'positive' : 'negative'}`}>{stock.quote?.change_pct == null ? '—' : `${stock.quote.change_pct >= 0 ? '+' : ''}${stock.quote.change_pct.toFixed(2)}%`}</td>
        <td className={`numeric potential-left ${potential > 0 ? 'positive' : potential < 0 ? 'negative' : ''}`} title="Entry-to-target distance is 100%; shows the percentage remaining at the latest price.">{formatPotentialLeft(potential)}</td>
      </tr>
    })}</tbody>
  </table></div>
}

function CandleChart({ candles, signal, symbol }) {
  if (!candles.length) return <div className="t-empty">No downloaded daily candles for this stock yet. Refresh the data to load its history.</div>
  const W = 680, H = 300, left = 12, right = 78, top = 20, bottom = 29
  const levels = signal ? [{ label: 'Entry', price: signal.entry, color: '#4776d9' }, { label: 'Stop', price: signal.stop_loss, color: 'var(--myalgo-pnl-loss-mark)' }, { label: 'Target', price: signal.target, color: 'var(--myalgo-pnl-profit)' }].filter((v) => v.price != null) : []
  const prices = [...candles.flatMap((c) => [c.high, c.low]), ...levels.map((l) => l.price)]
  const min = Math.min(...prices), max = Math.max(...prices), pad = (max - min || 1) * .1
  const y = (p) => top + (max + pad - p) / (max - min + 2 * pad) * (H - top - bottom)
  const step = (W - left - right) / candles.length
  const x = (i) => left + step * (i + .5)
  return <svg className="candle-chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Completed daily candle chart for ${symbol}`}>
    {[0, 1, 2, 3, 4].map((j) => { const price = min - pad + (max - min + 2 * pad) * j / 4; return <g key={j}><line x1={left} x2={W - right} y1={y(price)} y2={y(price)} stroke="#e9eef6" /><text x={W - right + 8} y={y(price) + 4} fill="#5c6b7f" fontSize="11">{money(price)}</text></g> })}
    {candles.map((c, i) => { const up = c.close >= c.open; return <g key={c.date}><title>{`${c.date} · Open ${c.open} · High ${c.high} · Low ${c.low} · Close ${c.close}`}</title><line x1={x(i)} x2={x(i)} y1={y(c.high)} y2={y(c.low)} stroke={up ? '#2d9c81' : '#cf7373'} /><rect x={x(i) - Math.max(1, step * .29)} y={Math.min(y(c.open), y(c.close))} width={Math.max(2, step * .58)} height={Math.max(1, Math.abs(y(c.open) - y(c.close)))} fill={up ? '#2d9c81' : '#cf7373'} />{i % Math.max(1, Math.floor(candles.length / 4)) === 0 && <text x={x(i)} y={H - 7} textAnchor="middle" fontSize="11" fill="#5c6b7f">{shortDate(c.date)}</text>}</g> })}
    {levels.map((level) => <g key={level.label}><line x1={left} x2={W - right} y1={y(level.price)} y2={y(level.price)} stroke={level.color} strokeDasharray="5 4" opacity=".75" /><text x={left + 4} y={y(level.price) - 4} fill={level.color} fontSize="11">{level.label} {money(level.price)}</text></g>)}
  </svg>
}

function StockDetail({ symbol, onClose, onWatch, watched, onHistory, onBuy, request = baseRequest }) {
  const [detail, setDetail] = useState(null)
  const [error, setError] = useState('')
  const closeRef = useRef(null)
  useEffect(() => {
    const controller = new AbortController()
    setDetail(null); setError('')
    request(`/api/terminal/stocks/${encodeURIComponent(symbol)}`, { signal: controller.signal }).then(setDetail).catch((e) => { if (e.name !== 'AbortError') setError(e.message) })
    closeRef.current?.focus()
    function key(event) {
      if (event.defaultPrevented || document.querySelector('[data-info-help-dialog]')) return
      if (event.key === 'Escape') onClose()
      if (event.key === 'Tab') {
        const items = [...document.querySelectorAll('.stock-dialog button, .stock-dialog a')].filter((element) => !element.disabled)
        if (event.shiftKey && document.activeElement === items[0]) { event.preventDefault(); items.at(-1)?.focus() }
        else if (!event.shiftKey && document.activeElement === items.at(-1)) { event.preventDefault(); items[0]?.focus() }
      }
    }
    document.addEventListener('keydown', key)
    return () => { controller.abort(); document.removeEventListener('keydown', key) }
  }, [symbol, onClose, request])
  const signal = detail?.signal
  const latestPrice = detail?.quote ? detail.quote.last_price : detail?.candles?.at(-1)?.close
  const potential = potentialLeft(signal?.entry, signal?.target, latestPrice)
  const priceDescription = detail?.quote?.source === 'kite_quote'
    ? `Latest market snapshot · ${detail.quote.as_of ? timestamp(detail.quote.as_of) : 'time unavailable'}`
    : `Latest completed daily close · ${shortDate(detail?.candles?.at(-1)?.date)}`
  return <div className="dialog-scrim" onClick={onClose}><section className="stock-dialog" role="dialog" aria-modal="true" aria-labelledby="detail-title" onClick={(e) => e.stopPropagation()}>
    <div className="detail-header"><div className="detail-header-stock"><StockLogo symbol={symbol} isin={detail?.isin} /><div><span className="t-eyebrow">STOCK WORKSPACE · NSE</span><h2 id="detail-title">{symbol}</h2><p>{detail?.company_name || 'Loading stock details…'}</p></div></div><InfoHelp title="Stock workspace">This card brings together one stock’s saved price, chart, signal and price plan. These are market observations and simulated analysis; opening the card does not place an order.</InfoHelp><button ref={closeRef} className="t-icon-button" onClick={onClose} aria-label="Close stock details"><Glyph type="close" /></button></div>
    {error ? <DismissibleNotice><div role="alert" className="t-alert">{error}</div></DismissibleNotice> : !detail ? <div className="t-empty"><span className="spinner" /> Loading daily history…</div> : <>
      <div className="detail-quote"><strong>₹{money(latestPrice)}</strong><span>{priceDescription}</span><InfoHelp title="Saved stock price">This is the latest price saved with the scan. Check its date and time before comparing it with a current broker quote. Daily-close prices can be older than a market snapshot.</InfoHelp><button className={`t-button small ${watched ? 'watched' : ''}`} onClick={() => onWatch(symbol)}><Glyph type="star" />{watched ? 'Watching' : 'Add to watchlist'}</button></div>
      <div className="detail-chart"><div className="section-caption"><strong>Daily price action</strong><InfoHelp title="Daily price chart">Each candle summarizes one completed trading day. The candle shows its opening and closing prices; the thin line shows that day’s highest and lowest prices. The dashed lines mark the signal’s entry, stop and target references.</InfoHelp><span>{detail.candles.length} completed candles</span></div><CandleChart candles={detail.candles} signal={signal} symbol={symbol} /></div>
      {signal ? <><div className="detail-signal-heading"><span className="setup-pill">{setupName(signal.scenario)}</span><span>Confirmed <time dateTime={signal.signal_date} className="signal-date">{shortDate(signal.signal_date)}</time></span></div><div className="trade-levels"><div><span className="info-metric-label">Entry<InfoHelp title="Signal entry">This is the signal day’s closing-price reference. A historical report tests a later entry at the next trading day’s opening price, which may differ.</InfoHelp></span><strong>₹{money(signal.entry)}</strong></div><div><span className="info-metric-label">Stop loss<InfoHelp title="Trade stop loss">A planned exit if the price falls. It limits the intended loss, but a sudden price gap can cause an exit below this level.</InfoHelp></span><strong >₹{money(signal.stop_loss)}</strong></div><div><span className="info-metric-label">Target<InfoHelp title="Trade target">The planned profit-taking price. It is a goal based on the strategy, not a guaranteed future price.</InfoHelp></span><strong >₹{money(signal.target)}</strong></div><div title="Entry-to-target distance is 100%; shows the percentage remaining at the latest price."><span className="info-metric-label">Potential left<InfoHelp title="Remaining price distance">The percentage of the original entry-to-target distance still left at the saved latest price. It measures price distance, not the chance of success.</InfoHelp></span><strong className={potential > 0 ? 'positive' : potential < 0 ? 'negative' : ''}>{formatPotentialLeft(potential)}</strong></div></div>
        <div className="info-heading-row"><h3 className="detail-section-title">Why it qualified</h3><InfoHelp title="Why this stock qualified">These measurements describe how the stock met the scan’s rules. They explain the signal; they do not prove that the next trade will be profitable.</InfoHelp></div><dl className="detail-facts"><div><dt className="info-metric-label">Reference<InfoHelp title="Reference level">An earlier price floor, ceiling or trend line used by the strategy to judge whether a new price move is meaningful.</InfoHelp></dt><dd>{signal.reference_kind} · ₹{money(signal.reference_price)}</dd></div><div><dt className="info-metric-label">Level tests<InfoHelp title="Level tests">How many earlier price touches support this reference level. More touches describe its history; they do not guarantee that the level will hold.</InfoHelp></dt><dd>{signal.reference_tests ?? '—'}</dd></div><div><dt className="info-metric-label">Consolidation<InfoHelp title="Consolidation">A period when the stock stayed in a relatively narrow price area before the signal. A direct bullish retest is a return-and-bounce setup instead of a new price pause.</InfoHelp></dt><dd>{signal.range_bars ? `${signal.range_bars} daily candles` : 'Direct bullish retest'}</dd></div><div><dt className="info-metric-label">Volume vs prior average<InfoHelp title="Volume strength">How much trading activity occurred on the signal day compared with its earlier average. A value of 2× means about twice the usual share volume.</InfoHelp></dt><dd>{signal.volume_ratio?.toFixed(2) ?? '—'}×</dd></div><div><dt className="info-metric-label">Reward / risk<InfoHelp title="Reward and risk">The planned target distance divided by the planned stop-loss distance. A value of 2R means ₹2 of planned gain for each ₹1 of initial risk, before costs. It does not describe the chance of winning.</InfoHelp></dt><dd>{signal.risk_reward?.toFixed(2) ?? '—'}R</dd></div><div><dt className="info-metric-label">Stop method<InfoHelp title="Stop method">The rule used to calculate this stock’s planned stop, such as placing it below a price range or using the signal candle’s size.</InfoHelp></dt><dd>{signal.stop_source}</dd></div><div><dt className="info-metric-label">Target method<InfoHelp title="Target method">The rule used to calculate this stock’s target, such as a multiple of the initial risk or an earlier price ceiling.</InfoHelp></dt><dd>{signal.target_source}</dd></div>{signal.target_shift_enabled && <div><dt className="info-metric-label">Target extension<InfoHelp title="Target extension">When enabled, the strategy can move the target higher at 80% of the original entry-to-target distance, using the next known resistance or a two-risk-distance fallback. The stop stays below entry or at break-even; a separate exit activates on a return to the original target. After the original target is reached, a return to that level closes the trade; gaps fill at the opening price.</InfoHelp></dt><dd>{signal.target_shift_activated ? `Extended to ₹${money(signal.target)} after the extension trigger` : `₹${money(signal.extension_target)} after the extension trigger`}</dd></div>}<div><dt className="info-metric-label">Observed since signal<InfoHelp title="Observed outcome">What later saved daily prices touched after the signal. Unresolved means neither exit level was touched. Ambiguous means both were touched on the same day and their order is unknown. These observations are not executed trades.</InfoHelp></dt><dd>{outcomeName(signal.outcome_state)}{signal.outcome_date ? ` · ${shortDate(signal.outcome_date)}` : ''}</dd></div></dl>
      </> : <div className="t-empty detail-no-signal"><Glyph type="search" size={24} /><strong>No qualifying signal in this scan window.</strong><p>This stock is in the universe but did not pass every setup and entry condition.</p></div>}
      {onBuy && <StockBuyButton symbol={symbol} stock={detail} onBuy={onBuy}>Buy in demo portfolio</StockBuyButton>}
      {signal && onHistory && <button className="t-button t-primary history-detail-link" onClick={() => onHistory(symbol)}><Glyph type="chart" />Analyze this stock’s history</button>}
      <p className="detail-disclaimer">Signals use completed daily candles. Entry, stop, and target are reference prices. Touch outcomes describe daily price observations, not executed trades.</p>
    </>}
  </section></div>
}

function Criteria({ settings }) {
  const groups = [
    ['Structure', [['Swing confirmation', `${settings.swing_bars} candles per side`], ['Minimum range', `${settings.min_range_bars} candles`], ['Maximum range', settings.max_range_bars || 'No fixed cap within lookback'], ['Reference lookback', `${settings.reference_lookback} sessions`], ['Short body', `≤ ${settings.short_body_atr} × prior ATR`]]],
    ['Breakout confirmation', [['Volume strength', `≥ ${settings.volume_multiple} × prior average`], ['Body strength', `≥ ${settings.body_multiple} × prior average`], ['Bullish body fraction', `≥ ${Math.round(settings.breakout_body_fraction * 100)}%`], ['Close location', `Top ${Math.round((1 - settings.breakout_close_position) * 100)}% of candle`], ['Momentum', `≥ ${settings.momentum_atr} × prior ATR`]]],
    ['Risk and targets', [['Breakout stop', settings.stop_mode === 'range' ? 'Below the range' : 'Twice the full candle size'], ['Stop buffer', `${settings.stop_buffer_atr} × prior ATR (at least one tick)`], ['Retest stop', settings.retest_stop === 'entry-candle' ? 'Twice the full retest candle size' : 'Below the local range'], ['Target', `${settings.reward_risk} × risk distance`], ['Price confirmation', 'Completed daily candle close']]],
  ]
  return <section className="criteria-panel"><div className="panel-heading"><div><h2>Strategy criteria</h2><p>The numerical definitions currently used by the breakout scanner.</p></div><InfoHelp title="Strategy criteria">These are the numerical rules used by the saved scan. Daily means one completed trading day per candle. Long only means the plan looks for a rise in price. The cash universe means the listed shares being scanned, rather than futures or options.</InfoHelp><span className="t-muted">Daily · Long only · Cash universe</span></div><div className="criteria-grid">{groups.map(([title, rows]) => <article key={title}><div className="info-heading-row"><h3>{title}</h3><InfoHelp title={`${title} rules`}>{title === 'Structure' ? 'These settings describe the earlier price pattern: how long it paused, which earlier highs and lows count, and how much history is examined. A candle is one trading day. ATR is a recent average of daily price movement.' : title === 'Breakout confirmation' ? 'These checks ask whether the move had enough trading activity and price strength. A multiple of 1.5 means one and a half times the earlier average. The candle’s body is the difference between its opening and closing price.' : 'These settings calculate the planned stop and target. Risk distance is the gap from entry to stop. A tick is the smallest permitted price step. Stops and targets are plans, not guaranteed fill prices.'}</InfoHelp></div><dl>{rows.map(([key, value]) => <div key={key}><dt>{key}</dt><dd>{value}</dd></div>)}</dl></article>)}</div><div className="t-info">The requirements leave numerical thresholds open. These documented defaults make the scan reproducible; they are strategy assumptions, not a performance guarantee.</div></section>
}

export default function Terminal({ session, onConnection, onSignOut, customer = false, requestMarket, downloadPrivate, privateWorkspace, onSaveWorkspace, accountClient, accountProfile, accountProfileLoading, accountProfileError, onAccountProfileChange, onAccountProfileReload, onSaveReport, reportsBusy, onOpenReports, buyIntent }) {
  const transport = requestMarket || baseRequest
  const request = useCallback((path, options = {}) => transport(path, (path.startsWith('/api/demo-portfolio') || path === '/api/backtests' || path.startsWith('/api/backtests/'))
    ? { ...options, headers: { ...options.headers, 'X-MyAlgo-Account-Scope': customer ? 'user' : 'administrator' } }
    : options), [transport, customer])
  const persisting = useRef(false)
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [errorEventId, setErrorEventId] = useState(0)
  const [dismissedErrorNotice, setDismissedErrorNotice] = useState('')
  const [dismissedFailedNotice, setDismissedFailedNotice] = useState('')
  const [dismissedCompleteNotice, setDismissedCompleteNotice] = useState('')
  const [view, setView] = useState(() => window.location.hash === '#portfolio' ? 'portfolio' : window.location.hash === '#history' ? 'history' : 'selected')
  const [darkMode, setDarkMode] = useState(() => {
    try { return (localStorage.getItem('myalgo-theme') || localStorage.getItem('myalgo-history-theme')) === 'dark' } catch { return false }
  })
  const [exportLabelRevealed, setExportLabelRevealed] = useState(false)
  const [dismissedUniverseNotice, setDismissedUniverseNotice] = useState('')
  const [historySymbol, setHistorySymbol] = useState('')
  const [historyJobId, setHistoryJobId] = useState('')
  const [query, setQuery] = useState('')
  const [searchExpanded, setSearchExpanded] = useState(false)
  const [scenario, setScenario] = useState('all')
  const [outcome, setOutcome] = useState('all')
  const [sort, setSort] = useState(privateWorkspace?.preferences?.sort || 'recent')
  const [windowDays, setWindowDays] = useState(20)
  const [ownerWatchlist, setWatchlist] = useState(() => customer ? [] : readWatchlist())
  const watchlist = customer ? privateWorkspace.watchlist : ownerWatchlist
  const [purchaseStock, setPurchaseStock] = useState(null)
  const [demoSnapshot, setDemoSnapshot] = useState(null)
  const closeDemoBuy = useCallback(() => setPurchaseStock(null), [])
  const openDemoBuy = useCallback((stock) => { setDetail(null); setPurchaseStock(stock) }, [])
  const buyBySymbol = useCallback(async (symbol) => {
    const stock = data?.stocks?.find((item) => item.symbol === symbol)
    if (stock) { openDemoBuy(stock); return }
    if (!symbol) { openDemoBuy({}); return }
    try { openDemoBuy(await request(`/api/terminal/stocks/${encodeURIComponent(symbol)}`)) }
    catch (error) { publishError(error.message) }
  }, [data, request, openDemoBuy])
  useEffect(() => {
    if (buyIntent) buyBySymbol(buyIntent.symbol)
  }, [buyIntent])
  const [detail, setDetail] = useState(null)
  const [profileOpen, setProfileOpen] = useState(false)
  const [avatarFailed, setAvatarFailed] = useState(false)
  const [accountMenuOpen, setAccountMenuOpen] = useState(false)
  const accountMenuRef = useRef(null)
  const accountMenuButtonRef = useRef(null)
  const [page, setPage] = useState(1)
  const [expandedOverview, setExpandedOverview] = useState(null)
  const overviewId = useId()
  const overviewButtons = useRef({})
  const searchButton = useRef(null)
  const searchInput = useRef(null)
  const [starting, setStarting] = useState(false)
  const [job, setJob] = useState(null)
  const completedJob = useRef('')
  const busy = starting || ['running', 'queued'].includes(job?.state)
  const closeDetail = useCallback(() => setDetail(null), [])
  const closeProfile = useCallback(() => {
    setProfileOpen(false)
    window.setTimeout(() => accountMenuButtonRef.current?.focus(), 0)
  }, [])

  useEffect(() => {
    if (searchExpanded) searchInput.current?.focus()
  }, [searchExpanded])

  function publishError(message) {
    if (message) setErrorEventId((current) => current + 1)
    setError(message)
  }

  useEffect(() => {
    try {
      localStorage.setItem('myalgo-theme', darkMode ? 'dark' : 'light')
      localStorage.setItem('myalgo-history-theme', darkMode ? 'dark' : 'light')
    } catch {}
  }, [darkMode])

  useEffect(() => {
    if (!accountMenuOpen) return undefined
    const items = () => Array.from(accountMenuRef.current?.querySelectorAll('[role="menuitem"]') || []).filter((item) => !item.disabled)
    items()[0]?.focus()
    function closeOnOutsidePointer(event) {
      if (!accountMenuRef.current?.contains(event.target)) setAccountMenuOpen(false)
    }
    function closeOnOutsideFocus(event) {
      if (!accountMenuRef.current?.contains(event.target)) setAccountMenuOpen(false)
    }
    function handleMenuKeys(event) {
      if (event.key === 'Escape') {
        event.preventDefault()
        setAccountMenuOpen(false)
        accountMenuButtonRef.current?.focus()
        return
      }
      const menuItems = items()
      if (!menuItems.length || !['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) return
      event.preventDefault()
      const index = menuItems.indexOf(document.activeElement)
      const next = event.key === 'Home' ? 0
        : event.key === 'End' ? menuItems.length - 1
          : (index + (event.key === 'ArrowDown' ? 1 : -1) + menuItems.length) % menuItems.length
      menuItems[next]?.focus()
    }
    document.addEventListener('pointerdown', closeOnOutsidePointer)
    document.addEventListener('focusin', closeOnOutsideFocus)
    document.addEventListener('keydown', handleMenuKeys)
    return () => {
      document.removeEventListener('pointerdown', closeOnOutsidePointer)
      document.removeEventListener('focusin', closeOnOutsideFocus)
      document.removeEventListener('keydown', handleMenuKeys)
    }
  }, [accountMenuOpen])

  useEffect(() => {
    if (!exportLabelRevealed) return undefined
    function dismissExportLabel(event) {
      if (!event.target.closest?.('.strategy-help-export')) setExportLabelRevealed(false)
    }
    document.addEventListener('pointerdown', dismissExportLabel)
    return () => document.removeEventListener('pointerdown', dismissExportLabel)
  }, [exportLabelRevealed])

  function handleExportClick(event) {
    if (event.detail > 0 && window.matchMedia?.('(hover: none)').matches && !exportLabelRevealed) {
      event.preventDefault()
      setExportLabelRevealed(true)
    }
  }

  function navigateView(next) {
    setExpandedOverview(null)
    setView(next); setScenario('all'); setOutcome('all'); setQuery('')
    window.history.replaceState(null, '', window.location.pathname + window.location.search + (['history', 'portfolio'].includes(next) ? `#${next}` : ''))
    if (document.scrollingElement) { document.scrollingElement.scrollTop = 0; document.scrollingElement.scrollLeft = 0 }
  }

  function analyzeHistory(symbol) {
    setHistorySymbol(symbol); setHistoryJobId(''); setDetail(null); navigateView('history')
  }

  const load = useCallback(async (signal) => {
    const snapshot = await request('/api/terminal', { signal })
    setData(snapshot); setJob(snapshot.job); setWindowDays(snapshot.summary.signal_sessions || 20)
    return snapshot
  }, [request, customer])

  useEffect(() => {
    const controller = new AbortController()
    load(controller.signal).catch((e) => { if (e.name !== 'AbortError') publishError(e.message) })
    return () => controller.abort()
  }, [load])

  useEffect(() => {
    if (!['running', 'queued'].includes(job?.state)) return
    let active = true
    const interval = setInterval(async () => {
      try {
        const result = await request('/api/terminal/job')
        if (!active) return
        setJob(result.job)
        if (result.job && !['running', 'queued'].includes(result.job.state) && completedJob.current !== result.job.id) {
          completedJob.current = result.job.id
          await load()
          if (result.job.state === 'failed' && active) publishError(result.job.message)
        }
      } catch (e) { if (active) publishError(e.message) }
    }, 2000)
    return () => { active = false; clearInterval(interval) }
  }, [job?.state, load])

  useEffect(() => { setPage(1) }, [view, query, scenario, outcome, sort])

  async function refresh() {
    if (busy) return
    setStarting(true); setError('')
    try {
      const result = await request(`/api/terminal/refresh?signal_days=${windowDays}`, { method: 'POST' })
      setJob(result.job)
    } catch (e) { publishError(e.message) }
    finally { setStarting(false) }
  }

  async function watch(symbol) {
    if (customer) {
      if (persisting.current) return
      persisting.current = true
      try {
        const next = watchlist.includes(symbol) ? watchlist.filter((s) => s !== symbol) : [...watchlist, symbol]
        await onSaveWorkspace({ ...privateWorkspace, watchlist: next })
      } finally { persisting.current = false }
      return
    }
    setWatchlist((current) => {
      const next = current.includes(symbol) ? current.filter((s) => s !== symbol) : [...current, symbol]
      try { localStorage.setItem('myalgo-watchlist', JSON.stringify(next)) } catch { /* Watchlist can still work for this page. */ }
      return next
    })
  }

  async function changeSort(next) {
    if (!customer) { setSort(next); return }
    if (persisting.current) return
    persisting.current = true
    try {
      if (await onSaveWorkspace({ ...privateWorkspace, preferences: { ...privateWorkspace.preferences, sort: next } })) setSort(next)
    } finally { persisting.current = false }
  }

  const rows = useMemo(() => {
    let items = (data?.stocks || []).filter((stock) => view === 'all' || (view === 'watchlist' ? watchlist.includes(stock.symbol) : stock.selected))
    const search = query.trim().toLowerCase()
    if (search) items = items.filter((s) => `${s.symbol} ${s.company_name}`.toLowerCase().includes(search))
    if (scenario !== 'all') items = items.filter((s) => setupName(s.signal?.scenario) === scenario)
    if (outcome !== 'all') items = items.filter((s) => s.signal?.outcome_state === outcome)
    return [...items].sort((a, b) => sort === 'az' ? a.symbol.localeCompare(b.symbol) : sort === 'change' ? (b.quote?.change_pct ?? -Infinity) - (a.quote?.change_pct ?? -Infinity) : sort === 'volume' ? (b.signal?.volume_ratio ?? 0) - (a.signal?.volume_ratio ?? 0) : (b.signal?.signal_date || '').localeCompare(a.signal?.signal_date || '') || a.symbol.localeCompare(b.symbol))
  }, [data, view, query, scenario, outcome, sort, watchlist])
  const pages = Math.max(1, Math.ceil(rows.length / 25))
  const currentPage = Math.min(page, pages)
  const visible = rows.slice((currentPage - 1) * 25, currentPage * 25)
  const summary = data?.summary || {}
  const latestSignals = (data?.signals || []).filter((s) => s.signal_date === summary.latest_session).length
  const unresolved = (data?.signals || []).filter((s) => s.outcome_state === 'unresolved').length
  const overviewTitles = { universe: 'Universe stocks', selected: 'Selected stocks', latest: 'Latest-day signals', unresolved: 'Unresolved signals' }
  const overviewRows = useMemo(() => {
    if (!expandedOverview) return []
    return (data?.stocks || []).filter((stock) => {
      if (expandedOverview === 'universe') return true
      if (!stock.selected || !stock.signal) return false
      if (expandedOverview === 'latest') return Boolean(summary.latest_session) && stock.signal.signal_date === summary.latest_session
      if (expandedOverview === 'unresolved') return stock.signal.outcome_state === 'unresolved'
      return true
    }).sort((a, b) => expandedOverview === 'universe' ? a.symbol.localeCompare(b.symbol) : (b.signal?.signal_date || '').localeCompare(a.signal?.signal_date || '') || a.symbol.localeCompare(b.symbol))
  }, [data?.stocks, expandedOverview, summary.latest_session])

  function collapseOverview() {
    overviewButtons.current[expandedOverview]?.focus()
    setExpandedOverview(null)
  }

  function handleSearchKeyDown(event) {
    if (event.key === 'Escape') {
      event.preventDefault()
      setSearchExpanded(false)
      searchButton.current?.focus()
    }
  }

  function overviewButton(key, label) {
    const expanded = expandedOverview === key
    return <button type="button" className="overview-expand-button" ref={(button) => { overviewButtons.current[key] = button }} aria-expanded={expanded} aria-controls={overviewId} aria-label={`${expanded ? 'Collapse' : 'View full'} list of ${label}`} disabled={!data} onClick={() => expanded ? collapseOverview() : setExpandedOverview(key)}>{expanded ? 'Collapse list' : 'View full list'}<Glyph type="arrow" size={13} /></button>
  }

  const stockSection = view === 'criteria' ? <Criteria settings={data?.settings || {}} /> : <section className={`stock-table-panel ${view === 'selected' ? 'is-ranked-signals' : ''}`}><div className="panel-heading"><div><h2>{view === 'all' ? 'The complete universe' : view === 'watchlist' ? 'Your watchlist' : 'Ranked breakout signals'}<span className="heading-count">{rows.length}</span></h2><p>{view === 'all' ? 'Every constituent, with signal eligibility and the latest available price.' : view === 'watchlist' ? customer ? 'Stocks you have starred, saved privately to your account.' : 'Stocks you have starred, saved on this browser.' : 'Latest qualifying signal per stock, sorted by confirmation date.'}</p></div><InfoHelp title={view === 'watchlist' ? 'Your watchlist' : 'Stock signal table'}>{view === 'watchlist' ? 'Stocks you have starred for easy reference. Starring a stock does not buy it or change its signal. The prices are saved snapshots.' : 'Each row shows the latest qualifying signal for a stock and its planned price levels. The date is when the signal was confirmed. Prices are saved observations and can differ from current broker prices. Use the information icons in the column headings to understand each value.'}</InfoHelp><div className={`stock-search ${searchExpanded ? 'is-expanded' : ''}`}>
      <input ref={searchInput} id="stock-search-input" aria-label="Search stocks" aria-hidden={!searchExpanded} tabIndex={searchExpanded ? 0 : -1} type="search" placeholder="Search symbol or company" value={query} onChange={(e) => setQuery(e.target.value)} onKeyDown={handleSearchKeyDown} />
      <button ref={searchButton} className="stock-search-trigger" type="button" aria-label={searchExpanded ? 'Close stock search' : query.trim() ? 'Open stock search, filter active' : 'Open stock search'} aria-expanded={searchExpanded} aria-controls="stock-search-input" onClick={() => setSearchExpanded((expanded) => !expanded)}><Glyph type="search" size={17} /></button>
    </div></div>
    <div className="table-filters" role="group" aria-label="Stock filters">
      <label><span>Setup</span><select aria-label="Filter setup" value={scenario} onChange={(e) => setScenario(e.target.value)}><option value="all">All setups</option>{['Resistance breakout', 'Continuation breakout', 'Bullish retest', 'Support breakout'].map((n) => <option key={n}>{n}</option>)}</select></label>
      <label><span>Observation</span><select aria-label="Filter outcome" value={outcome} onChange={(e) => setOutcome(e.target.value)}><option value="all">All observations</option><option value="unresolved">Unresolved</option><option value="stop_touched">Stop touched</option><option value="target_touched">Target touched</option><option value="ambiguous">Ambiguous</option></select></label>
      <label><span>Sort</span><select aria-label="Sort stocks" value={sort} onChange={(e) => changeSort(e.target.value)}><option value="recent">Most recent signal</option><option value="az">Symbol A–Z</option><option value="change">Day change ↓</option><option value="volume">Signal volume strength ↓</option></select></label>
    </div>
    <p className="mobile-scroll-hint">Scroll the table sideways for price snapshots →</p><StockTable stocks={visible} watchlist={watchlist} onWatch={watch} onDetail={setDetail} summary={summary} onBuy={openDemoBuy} />
    {!data && !error && <div className="t-empty"><span className="spinner" /> Loading your market workspace…</div>}{data && !rows.length && <div className="t-empty"><Glyph type={view === 'watchlist' ? 'star' : 'search'} size={28} /><strong>{view === 'watchlist' ? 'Your watchlist is ready for its first stock.' : 'No stocks match these filters.'}</strong><p>{view === 'watchlist' ? 'Star any stock from the selected list or the full universe.' : 'Try a different search, setup, or observation filter.'}</p></div>}
    <div className="table-pagination"><span>{rows.length ? (currentPage - 1) * 25 + 1 : 0}–{Math.min(currentPage * 25, rows.length)} of {rows.length} stocks</span><div><button disabled={currentPage <= 1} onClick={() => setPage(currentPage - 1)}>Previous</button><span>{currentPage} / {pages}</span><button disabled={currentPage >= pages} onClick={() => setPage(currentPage + 1)}>Next</button></div></div>
  </section>

  const progress = job?.total ? Math.min(100, Math.round(job.completed / job.total * 100)) : 0
  const universeNoticeKey = `${summary.completed_at || ''}:${summary.latest_session || ''}:${summary.universe || ''}`
  const errorNoticeKey = `${errorEventId}:${error}`
  const failedNoticeKey = `${job?.id || ''}:${job?.message || ''}`
  const completeNoticeKey = `${job?.id || ''}:${job?.message || ''}`
  const avatarSource = accountProfile?.avatar_data || accountProfile?.google_avatar_url
  useEffect(() => { setAvatarFailed(false) }, [avatarSource])
  const showAvatarImage = Boolean(avatarSource) && !avatarFailed
  const accountDisplayName = customer ? accountProfile?.display_name || session?.display_name || 'My account' : session?.display_name || 'Kite account'
  const accountInitial = ((customer ? accountProfile?.display_name || session?.display_name : session?.display_name) || '').trim().slice(0, 1).toUpperCase() || (customer ? 'M' : 'K')
  const accountMenuId = useId()
  const nav = [['selected', 'chart', 'Selected stocks', summary.selected_count], ['watchlist', 'star', 'Watchlist', watchlist.length], ['portfolio', 'grid', 'Demo portfolio', null], ['history', 'refresh', 'Historical analysis', null]]

  return <StockActionsContext.Provider value={buyBySymbol}><div className="terminal-shell" data-theme={darkMode ? 'dark' : 'light'}>
    <header className="terminal-site-header">
      <a className="brand terminal-brand" href="/" aria-label="Spicy Pips home"><BrandLogo /><span className="terminal-tag">TERMINAL</span></a>
      <div className="terminal-header-actions">
        <HeaderStockSearch stocks={data?.stocks || []} loading={!data} onDetail={setDetail} onBuy={openDemoBuy} />
        <AboutLink />
        <CoffeeLink />
        {session && <div className="terminal-account-menu" ref={accountMenuRef}>
          <button ref={accountMenuButtonRef} className="terminal-profile-trigger" type="button" aria-label={`${accountDisplayName} account menu`} aria-haspopup="menu" aria-expanded={accountMenuOpen} aria-controls={accountMenuId} onClick={() => setAccountMenuOpen((open) => !open)}>
            <span className="account-avatar">{showAvatarImage ? <img src={avatarSource} alt="" onError={() => setAvatarFailed(true)} /> : accountInitial}</span>
          </button>
          {accountMenuOpen && <div className="terminal-profile-menu" id={accountMenuId} role="menu" aria-label="Account menu">
            <div className="terminal-profile-menu-account"><strong>{accountDisplayName}</strong><span>{customer ? 'Personal account' : 'Administrator account'}</span></div>
            {customer
              ? <button type="button" role="menuitem" onClick={() => { setAccountMenuOpen(false); setProfileOpen(true) }}>My Profile</button>
              : <button type="button" role="menuitem" onClick={() => { setAccountMenuOpen(false); onConnection?.() }}>Manage Kite connection</button>}
            <button type="button" role="menuitem" aria-pressed={darkMode} onClick={() => { setDarkMode((value) => !value); setAccountMenuOpen(false); accountMenuButtonRef.current?.focus() }}>{darkMode ? 'Light mode' : 'Dark mode'}</button>
            {(onSignOut || customer) && <button type="button" role="menuitem" className="terminal-profile-signout" onClick={() => { setAccountMenuOpen(false); (onSignOut || onConnection)?.() }}>Sign out</button>}
          </div>}
        </div>}
      </div>
    </header>
    <aside className="terminal-sidebar" tabIndex={0} aria-label="Terminal workspace navigation">
      <div className="sidebar-caption">YOUR WORKSPACE</div>
      <nav aria-label="Terminal navigation">
        {nav.map(([key, icon, title, count]) => <button key={key} className={view === key ? 'active' : ''} onClick={() => { if (key === 'history') { setHistorySymbol(''); setHistoryJobId('') }; navigateView(key) }}><Glyph type={icon} /><span>{title}</span>{count != null && <small>{count || 0}</small>}</button>)}
      </nav>
    </aside>
    <div className="terminal-main">
      <main className="terminal-content">{view === 'portfolio' ? <DemoPortfolio request={request} onBuy={openDemoBuy} initialPortfolio={demoSnapshot} /> : view === 'history' ? <AsyncSection label="historical analysis"><HistoricalAnalysis initialSymbol={historySymbol} initialJobId={historyJobId} onConnection={customer ? undefined : onConnection} requestMarket={request} downloadPrivate={customer ? downloadPrivate : undefined} /></AsyncSection> : <><section className="terminal-title-row"><div><span className="t-eyebrow">FIND YOUR NEXT SETUP</span><h1>Market terminal<span className="heading-dot">.</span></h1><p>{view === 'watchlist' ? 'Your saved stocks, ready for review.' : 'Your universe, filtered by the breakout algo. Most recent signals first.'}{customer && view === 'selected' ? ' Scans update the shared market results for everyone.' : ''}</p></div><div className="terminal-actions"><StrategyGuide settings={data?.settings} /><AngelOneSettings />{!customer && <a aria-label="Export signals" className={`strategy-help-export ${exportLabelRevealed ? 'label-revealed' : ''}`} href="/api/terminal/export" download onClick={handleExportClick}><Glyph type="download" /><span className="strategy-help-export-label" aria-hidden="true">Export signals</span></a>}<button className="t-button t-primary" onClick={refresh} disabled={busy}>{busy ? <span className="spinner" /> : <Glyph type="refresh" />}{busy ? 'Refreshing…' : customer ? 'Refresh shared data & run scanner' : 'Refresh data & run algo'}</button></div></section>
      {view === 'watchlist' && stockSection}
      {summary.needs_management_refresh && <DismissibleNotice><div className="history-warning" role="status">Saved signals use earlier exit rules. Refresh data &amp; run algo to apply the entry-capped stop and separate target-return exit.</div></DismissibleNotice>}
      {summary.needs_universe_refresh && dismissedUniverseNotice !== universeNoticeKey && <div className="history-warning terminal-notice" role="status" aria-label="Saved universe notification"><span className="terminal-notice-icon" aria-hidden="true"><Glyph type="info" size={17} /></span><span className="terminal-notice-copy"><strong>Saved results use {summary.universe}</strong><span>Refresh data &amp; run algo to scan the current Nifty Total Market universe.</span></span><button type="button" className="terminal-notice-dismiss" aria-label="Dismiss saved universe notice" onClick={() => setDismissedUniverseNotice(universeNoticeKey)}><Glyph type="close" size={15} /></button></div>}
      {error && dismissedErrorNotice !== errorNoticeKey && <div className="t-alert terminal-notice" role="alert" aria-label="Market terminal error"><span className="terminal-notice-icon" aria-hidden="true"><Glyph type="alert" size={17} /></span><span className="terminal-notice-copy">{error}</span><div className="terminal-notice-actions"><button type="button" onClick={() => { setError(''); load().catch((e) => publishError(e.message)) }}>Retry</button>{!customer && <button type="button" onClick={onConnection}>Connection</button>}</div><button type="button" className="terminal-notice-dismiss" aria-label="Dismiss error notification" onClick={() => setDismissedErrorNotice(errorNoticeKey)}><Glyph type="close" size={15} /></button></div>}
      {!error && !busy && job?.state === 'failed' && dismissedFailedNotice !== failedNoticeKey && <div className="t-alert terminal-notice" role="alert" aria-label="Failed refresh notification"><span className="terminal-notice-icon" aria-hidden="true"><Glyph type="alert" size={17} /></span><span className="terminal-notice-copy">{job.message}</span><div className="terminal-notice-actions"><button type="button" onClick={refresh}>Retry refresh</button>{!customer && <button type="button" onClick={onConnection}>Connection</button>}</div><button type="button" className="terminal-notice-dismiss" aria-label="Dismiss failed refresh notification" onClick={() => setDismissedFailedNotice(failedNoticeKey)}><Glyph type="close" size={15} /></button></div>}
      {busy && <section className="scan-progress" role="status" aria-live="polite"><div className="scan-progress-heading"><span className="spinner" /><strong>{job?.phase === 'scanning' ? 'Evaluating strategy conditions' : job?.phase === 'preparing' || starting ? 'Preparing fresh market data' : 'Downloading fresh daily candles'}</strong><span>{job?.completed || 0} / {job?.total || 750} stocks</span></div><div className="progress-track"><div style={{ width: `${Math.max(2, progress)}%` }} /></div><p>{job?.last_symbol && <>Last downloaded: <StockName symbol={job.last_symbol} />. </>}Your previous results remain available. This continues if you reload the page.</p></section>}
      {!busy && job?.state === 'complete' && dismissedCompleteNotice !== completeNoticeKey && <div className="scan-finished terminal-notice" role="status" aria-label="Completed refresh notification"><span className="terminal-notice-icon" aria-hidden="true">✓</span><span className="terminal-notice-copy">{job.message}</span><button type="button" className="terminal-notice-dismiss" aria-label="Dismiss completed refresh notification" onClick={() => setDismissedCompleteNotice(completeNoticeKey)}><Glyph type="close" size={15} /></button></div>}
      {view !== 'watchlist' && <section className="terminal-stats" aria-label="Scan overview">
        <article className={expandedOverview === 'universe' ? 'overview-is-expanded' : ''}><span>Universe coverage<InfoHelp title="Universe coverage">The number of securities successfully checked, compared with the number on the published universe list. Missing histories or mappings can make coverage incomplete.</InfoHelp></span><strong>{summary.scanned_count ?? '—'}<small> / {summary.universe_count || 750}</small></strong><p>{summary.configured_universe || summary.universe || 'Nifty Total Market'}</p>{overviewButton('universe', 'universe stocks')}</article>
        <article className={expandedOverview === 'selected' ? 'overview-is-expanded' : ''}><span>Selected stocks<InfoHelp title="Selected stocks">Stocks with at least one qualifying signal inside the chosen scan window. The list keeps the newest qualifying signal for each stock. A qualifying signal is not a promise of profit.</InfoHelp></span><strong>{summary.selected_count ?? '—'}<small className="stat-tag">QUALIFIED</small></strong><p>Last {summary.signal_sessions || 20} trading sessions</p>{overviewButton('selected', 'selected stocks')}</article>
        <article className={expandedOverview === 'latest' ? 'overview-is-expanded' : ''}><span>Latest-day signals<InfoHelp title="Latest-day signals">How many stocks have a qualifying signal on the latest completed trading day in the saved data. Weekends and holidays do not create a new daily candle.</InfoHelp></span><strong>{data ? latestSignals : '—'}</strong><p>Daily candle · {shortDate(summary.latest_session)}</p>{overviewButton('latest', 'latest-day signals')}</article>
        <article className={expandedOverview === 'unresolved' ? 'overview-is-expanded' : ''}><span>Unresolved signals<InfoHelp title="Unresolved signals">Signals whose later saved prices have not touched either the stop or target. This does not mean the plan succeeded or failed; more completed trading days may be needed.</InfoHelp></span><strong>{data ? unresolved : '—'}</strong><p>No later stop or target touch observed</p>{overviewButton('unresolved', 'unresolved signals')}</article>
      </section>}
      {view !== 'watchlist' && expandedOverview && <section id={overviewId} className="stock-table-panel overview-stock-list" role="region" aria-label={`${overviewTitles[expandedOverview]} full list`}>
        <div className="panel-heading"><div><h2>{overviewTitles[expandedOverview]}<span className="heading-count">{overviewRows.length}</span></h2><p>Every stock in this section. Select a stock to open its chart.</p></div><InfoHelp title="Expanded stock list">This list contains all stocks represented by the overview card you opened. Select a stock for its chart and signal details. Stars add stocks to your watchlist.</InfoHelp><button type="button" className="t-button small" onClick={collapseOverview} aria-label="Close expanded stock list"><Glyph type="close" size={14} />Collapse list</button></div>
        <div className="overview-list-summary" role="status">Showing all {overviewRows.length} {overviewRows.length === 1 ? 'stock' : 'stocks'} · Scroll inside the list to see more.</div>
        <StockTable stocks={overviewRows} watchlist={watchlist} onWatch={watch} onDetail={setDetail} summary={summary} onBuy={openDemoBuy} />
        {!overviewRows.length && <div className="t-empty"><strong>No stocks in this section yet.</strong><p>The full list updates when new scan results are available.</p></div>}
      </section>}

      <div className="data-freshness"><InfoHelp title="Data freshness and scan window">The date and update time show how recent the saved scan is. The scan window counts completed trading sessions, not calendar days. A window of 20 sessions is roughly four normal trading weeks.</InfoHelp><span><i />{summary.latest_session ? `Completed daily candles through ${shortDate(summary.latest_session)}` : 'No completed scan yet'}<span className="freshness-separator">·</span>Updated {timestamp(summary.completed_at)}</span><label>Scan window<select aria-label="Scan window" value={windowDays} onChange={(e) => setWindowDays(Number(e.target.value))} disabled={busy}>{[5, 10, 20, 40, 60, 120].map((n) => <option key={n} value={n}>{n} sessions</option>)}</select></label></div>
      {view !== 'watchlist' && stockSection}
      <footer className="terminal-footer"><span><span className="connected-dot" />Kite Connect market data<span>·</span>NSE cash universe</span><p>Daily signals use completed candles. Stock-table prices reflect the last scan snapshot; the market ticker refreshes independently. Signals are observations, not executed orders.</p></footer>
    </>}</main></div>
    {detail && <StockDetail symbol={detail} onClose={closeDetail} onWatch={watch} watched={watchlist.includes(detail)} onHistory={analyzeHistory} onBuy={openDemoBuy} request={request} />}
    {purchaseStock && <DemoPurchaseDialog stocks={data?.stocks || []} initialStock={purchaseStock} request={request} onClose={closeDemoBuy} onPurchased={(value) => { setDemoSnapshot(value); setPurchaseStock(null); navigateView('portfolio') }} />}
    {profileOpen && customer && (accountClient ? <UserProfileDialog client={accountClient} profile={accountProfile} loading={accountProfileLoading} error={accountProfileError} onReload={onAccountProfileReload} onProfileChange={onAccountProfileChange} onSignOut={onSignOut || onConnection} onSaveReport={onSaveReport} reportsBusy={reportsBusy} onOpenReports={onOpenReports} onClose={closeProfile} /> : <LocalAccountDialog session={session} onSignOut={onSignOut || onConnection} onSaveReport={onSaveReport} reportsBusy={reportsBusy} onOpenReports={onOpenReports} onClose={closeProfile} />)}
  </div></StockActionsContext.Provider>
}
