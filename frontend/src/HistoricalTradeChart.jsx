import DismissibleNotice from './DismissibleNotice.jsx'
import { riskStopLoss } from './tradeStops.js'
import { useEffect, useId, useRef, useState } from 'react'
import InfoHelp from './InfoHelp.jsx'
import StockLogo from './StockLogo.jsx'

const price = (value) => value == null || !Number.isFinite(Number(value)) ? '—' : `₹${new Intl.NumberFormat('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(value)}`
const date = (value) => value ? new Date(value.slice(0, 10) + 'T12:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : '—'
const compact = (value) => new Intl.NumberFormat('en-IN', { notation: 'compact', maximumFractionDigits: 1 }).format(value)

function Candles({ candles, trade, symbol }) {
  const [view, setView] = useState('full')
  const [inspected, setInspected] = useState(null)
  const clipId = `trade-chart-${useId().replaceAll(':', '')}`
  const effectiveStop = riskStopLoss(trade)
  const effectiveTarget = trade.effective_target ?? trade.target
  const signalIndex = candles.findIndex((c) => c.date === trade.signal_date)
  const exitIndex = candles.findIndex((c) => c.date === trade.exit_date)
  const rows = view === 'entry' ? candles.slice(Math.max(0, signalIndex - 30), signalIndex + 12)
    : view === 'exit' && exitIndex >= 0 ? candles.slice(Math.max(0, exitIndex - 20), exitIndex + 11) : candles
  const focusIndex = Math.min(rows.length - 1, inspected ?? Math.max(0, rows.findIndex((c) => c.date === (view === 'exit' ? trade.exit_date : trade.signal_date))))
  const candle = rows[focusIndex]
  const W = 960, H = 430, left = 18, right = 126, top = 62, bottom = 300, volumeTop = 328, volumeBottom = 377
  const levels = [{ name: 'Stop', value: effectiveStop, color: 'var(--myalgo-pnl-loss-mark)' }, { name: 'Target', value: effectiveTarget, color: 'var(--myalgo-pnl-profit-mark)' }].filter((level) => level.value != null)
  const prices = [...rows.flatMap((c) => [c.high, c.low]), ...levels.map((level) => level.value), ...[trade.entry_price, trade.exit_price].filter((value) => value != null)]
  const min = Math.min(...prices), max = Math.max(...prices), pad = (max - min || 1) * .12
  const y = (value) => top + (max + pad - value) / (max - min + 2 * pad) * (bottom - top)
  const step = (W - left - right) / rows.length
  const x = (i) => left + step * (i + .5)
  const maximumVolume = Math.max(1, ...rows.map((c) => c.volume))
  const markers = [
    { name: 'Signal', date: trade.signal_date, value: trade.signal_price ?? trade.signal?.['Entry price'], color: '#7e8baa', labelY: 15 },
    { name: 'Entry', date: trade.entry_date, value: trade.entry_price, color: '#3875da', labelY: 33 },
    { name: 'Exit', date: trade.exit_date, value: trade.exit_price, color: trade.net_pnl == null ? '#b08039' : trade.net_pnl < 0 ? 'var(--myalgo-pnl-loss-mark)' : 'var(--myalgo-pnl-profit-mark)', labelY: 51 },
  ].map((marker) => ({ ...marker, index: rows.findIndex((c) => c.date === marker.date) })).filter((marker) => marker.index >= 0)
  const labelPositions = [...levels].sort((a, b) => y(a.value) - y(b.value))
  labelPositions.forEach((level, index) => { level.labelY = Math.max(y(level.value), index ? labelPositions[index - 1].labelY + 17 : top + 5) })
  const entryAt = rows.findIndex((c) => c.date === trade.entry_date), exitAt = rows.findIndex((c) => c.date === trade.exit_date)
  const positionVisible = trade.entry_date && trade.entry_date <= rows.at(-1).date && (!trade.exit_date || trade.exit_date >= rows[0].date)
  const regionLeft = entryAt >= 0 ? x(entryAt) - step / 2 : left
  const regionRight = exitAt >= 0 ? x(exitAt) + step / 2 : W - right

  return <>
    <div className="trade-chart-heading"><div><div className="info-heading-row"><StockLogo symbol={symbol} /><h3>Daily price action <span>{symbol}</span></h3><InfoHelp title="Daily price action">Each candle shows one trading day’s opening, highest, lowest, and closing prices. Green means the close was at or above the open; pink means it was below. The bars underneath show the number of shares traded. This chart uses the report’s saved daily prices.</InfoHelp></div><p>{date(rows[0].date)} – {date(rows.at(-1).date)} · {rows.length} candles</p></div><div className="history-tabs" role="group" aria-label="Trade chart view">{[['full', 'Full trade'], ['entry', 'Entry setup'], ['exit', 'Exit context']].map(([key, label]) => <button key={key} type="button" disabled={key === 'exit' && !trade.exit_date} aria-pressed={view === key} onClick={() => { setView(key); setInspected(null) }}>{label}</button>)}</div></div>
    <div className="trade-candle-readout" role="status" aria-label="Inspected candle" aria-live="polite"><strong>{date(candle.date)}</strong><span>Open <b>{price(candle.open)}</b><InfoHelp title="Daily open">The first price in this saved trading day’s candle. This is different from a trade’s entry price, which may include simulated slippage.</InfoHelp></span><span>High <b>{price(candle.high)}</b><InfoHelp title="Daily high">The highest recorded price in this trading day’s candle.</InfoHelp></span><span>Low <b>{price(candle.low)}</b><InfoHelp title="Daily low">The lowest recorded price in this trading day’s candle.</InfoHelp></span><span>Close <b>{price(candle.close)}</b><InfoHelp title="Daily close">The final price in this saved trading day’s candle. Signal rules are checked after the trading day is complete.</InfoHelp></span><span>Volume <b>{compact(candle.volume)}</b><InfoHelp title="Daily volume">The number of shares traded during this trading day. K means thousand, and M means million.</InfoHelp></span></div>
    <div className="trade-chart-canvas"><svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Candlestick chart for ${symbol}, signal ${date(trade.signal_date)}`}>
      <defs><clipPath id={clipId}><rect x={left} y={top} width={W - left - right} height={bottom - top} /></clipPath></defs>
      {[0, 1, 2, 3].map((i) => { const value = min - pad + (max - min + 2 * pad) * i / 3; return <g key={i}><line x1={left} x2={W - right} y1={y(value)} y2={y(value)} stroke="#e9eef6" /><text x={W - right + 10} y={y(value) + 4} fontSize="12" fill="#556a86">{price(value)}</text></g> })}
      <g clipPath={`url(#${clipId})`}>
        {positionVisible && trade.entry_price != null && <>
          <rect x={regionLeft} y={Math.min(y(effectiveTarget), y(trade.entry_price))} width={Math.max(0, regionRight - regionLeft)} height={Math.abs(y(trade.entry_price) - y(effectiveTarget))} fill="var(--myalgo-pnl-profit)" opacity=".055" />
          <rect x={regionLeft} y={Math.min(y(trade.entry_price), y(effectiveStop))} width={Math.max(0, regionRight - regionLeft)} height={Math.abs(y(effectiveStop) - y(trade.entry_price))} fill="var(--myalgo-pnl-loss-mark)" opacity=".05" />
          <line x1={regionLeft} x2={regionRight} y1={y(trade.entry_price)} y2={y(trade.entry_price)} stroke="#3875da" strokeDasharray="3 4" opacity=".6" />
        </>}
        {rows.map((c, i) => { const color = c.close >= c.open ? 'var(--myalgo-pnl-profit-mark)' : 'var(--myalgo-pnl-loss-mark)'; return <g key={c.date}><line x1={x(i)} x2={x(i)} y1={y(c.high)} y2={y(c.low)} stroke={color} strokeWidth="1" /><rect x={x(i) - Math.max(.6, Math.min(5, step * .28))} y={Math.min(y(c.open), y(c.close))} width={Math.max(1.2, Math.min(10, step * .56))} height={Math.max(1, Math.abs(y(c.open) - y(c.close)))} fill={color} /></g> })}
      </g>
      {levels.map((level) => <line key={level.name} x1={left} x2={W - right} y1={y(level.value)} y2={y(level.value)} stroke={level.color} strokeDasharray="5 4" opacity=".85" />)}
      {labelPositions.map((level) => <g key={level.name}><rect x={W - right + 5} y={level.labelY - 11} width={right - 9} height="17" rx="3" fill="#fff" /><text x={W - right + 10} y={level.labelY + 1} fill={level.color} fontSize="12">{level.name} {price(level.value)}</text></g>)}
      <line x1={left} x2={W - right} y1={volumeTop - 10} y2={volumeTop - 10} stroke="#edf1f7" /><text x={W - right + 10} y={volumeTop + 12} fill="#556a86" fontSize="12">Volume</text>
        {rows.map((c, i) => { const height = c.volume / maximumVolume * (volumeBottom - volumeTop); return <rect key={c.date} x={x(i) - Math.min(5, step * .28)} y={volumeBottom - height} width={Math.max(1, Math.min(10, step * .56))} height={height} fill={c.close >= c.open ? 'var(--myalgo-pnl-profit-mark)' : 'var(--myalgo-pnl-loss-mark)'} opacity=".3" /> })}
      {markers.map((marker) => <g key={marker.name}><line x1={x(marker.index)} x2={x(marker.index)} y1={marker.labelY + 5} y2={bottom} stroke={marker.color} strokeDasharray="3 5" opacity=".5" /><text x={Math.max(left + 20, Math.min(W - right - 20, x(marker.index)))} y={marker.labelY} fill={marker.color} textAnchor="middle" fontSize="12" fontWeight="600">{marker.name}</text>{marker.value != null && <circle cx={x(marker.index)} cy={y(Number(marker.value))} r="4.5" fill={marker.color} stroke="#fff" strokeWidth="1.5" />}</g>)}
      <line x1={x(focusIndex)} x2={x(focusIndex)} y1={top} y2={volumeBottom} stroke="#9fadc3" strokeDasharray="2 4" opacity=".7" />
      {[0, Math.floor((rows.length - 1) / 2), rows.length - 1].filter((value, index, list) => list.indexOf(value) === index).map((i) => <text key={i} x={x(i)} y={H - 17} textAnchor={i === 0 ? 'start' : i === rows.length - 1 ? 'end' : 'middle'} fontSize="12" fill="#556a86">{date(rows[i].date)}</text>)}
      {rows.map((c, i) => <rect key={c.date} x={left + step * i} y={top} width={step} height={volumeBottom - top} fill="transparent" onMouseEnter={() => setInspected(i)}><title>{`${date(c.date)} · Open ${price(c.open)} · High ${price(c.high)} · Low ${price(c.low)} · Close ${price(c.close)} · Volume ${c.volume}`}</title></rect>)}
    </svg></div>
    <label className="trade-inspect-control">Inspect candle<input type="range" aria-label="Inspect trade candle" min="0" max={rows.length - 1} value={focusIndex} disabled={rows.length < 2} onChange={(e) => setInspected(Number(e.target.value))} /><span>{date(candle.date)}</span></label>
    <div className="trade-chart-levels"><span className="signal"><i />Signal <strong>{price(trade.signal_price ?? Number(trade.signal?.['Entry price']))}</strong><InfoHelp title="Signal price">The closing price on the day the signal rules qualified. It is a reference price; the historical simulation may enter at a different next-session price.</InfoHelp></span><span className="entry"><i />Entry <strong>{price(trade.entry_price)}</strong>{trade.entry_date && <small>{date(trade.entry_date)}</small>}<InfoHelp title="Chart entry">The simulated buy price and date, including the chosen slippage. A dash means no entry happened in this report.</InfoHelp></span><span className="stop"><i />Stop <strong >{price(effectiveStop)}</strong><InfoHelp title="Chart stop">The current planned lower exit for this saved trade. It may be the initial stop, entry after the halfway break-even trigger, with no move above entry. The saved trade’s rules determine which applies. A price gap can cause an exit at a worse price.</InfoHelp></span><span className="target"><i />Target <strong >{price(effectiveTarget)}</strong><InfoHelp title="Chart target">The current planned higher exit for this saved trade. It may have been extended if that rule was enabled. Reaching the target is not guaranteed.</InfoHelp></span><span className={`exit ${trade.net_pnl == null ? '' : trade.net_pnl < 0 ? 'negative' : 'positive'}`}><i />Exit <strong>{price(trade.exit_price)}</strong>{trade.exit_date && <small>{date(trade.exit_date)}</small>}<InfoHelp title="Chart exit">The simulated sale price and date after an exit rule triggered. A dash means the trade is still open or was never entered.</InfoHelp></span></div>
    <p className="trade-chart-note">Saved candles from this analysis, including surrounding setup context. Entry and exit markers show simulated fills, including slippage. {trade.status === 'pending' ? 'This signal has no entry yet.' : trade.status === 'skipped' ? 'This signal was skipped; no entry or exit is plotted.' : trade.status === 'open' ? 'This trade was still open at the end of the analysis.' : ''} {trade.ambiguous ? 'Both stop and target touched on the exit day; daily candles cannot establish which happened first.' : ''}</p>
  </>
}

export default function HistoricalTradeChart({ analysisId, trade, cache, request }) {
  const chartRef = useRef(null)
  const [data, setData] = useState(() => cache.get(trade.signal_date) || null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    if (data) {
      const scrollArea = chartRef.current?.closest('.history-table-scroll')
      if (scrollArea) scrollArea.scrollLeft = 0
    }
  }, [data])
  useEffect(() => {
    const controller = new AbortController()
    const saved = cache.get(trade.signal_date)
    if (saved) { setData(saved); return () => controller.abort() }
    setError(''); setData(null)
    request(`/api/backtests/${encodeURIComponent(analysisId)}/trades/${encodeURIComponent(trade.signal_date)}/chart`, { signal: controller.signal })
      .then((value) => { if (!controller.signal.aborted) { cache.set(trade.signal_date, value); setData(value) } })
      .catch((e) => { if (!controller.signal.aborted) setError(e.message) })
    return () => controller.abort()
  }, [analysisId, trade.signal_date, cache, request, attempt])
  return <div className="historical-trade-chart" ref={chartRef}>
    {error ? <DismissibleNotice><div className="trade-chart-error" role="alert"><span>{error}</span><button type="button" className="history-text-button" onClick={() => setAttempt((value) => value + 1)}>Retry chart</button></div></DismissibleNotice>
      : !data ? <div className="trade-chart-loading" role="status"><span className="spinner" />Loading this trade’s price chart…</div>
      : !data.candles.length ? <p className="trade-chart-note">No saved candles are available for this trade.</p>
      : <Candles candles={data.candles} trade={trade} symbol={data.symbol} />}
  </div>
}
