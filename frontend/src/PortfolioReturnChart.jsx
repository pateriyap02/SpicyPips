import { useEffect, useId, useRef, useState } from 'react'
import { formatReturnPercent } from './tradeReturns.js'
import InfoDisclosure from './InfoDisclosure.jsx'

const date = (value) => new Date(`${value}T12:00:00+05:30`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: '2-digit', timeZone: 'Asia/Kolkata' })
const tone = (value) => value == null || value === 0 ? '' : value < 0 ? 'negative' : 'positive'

export default function PortfolioReturnChart({ portfolio }) {
  const canvas = useRef(null)
  const [width, setWidth] = useState(640)
  const [selectedIndex, setSelectedIndex] = useState(null)
  const gradient = `portfolio-return-${useId().replace(/:/g, '')}`
  const points = (portfolio.return_history || []).filter((point) => Number.isFinite(point.return_pct))
  const selected = selectedIndex == null ? points.length - 1 : Math.min(selectedIndex, points.length - 1)
  const current = points[selected]

  useEffect(() => {
    const element = canvas.current
    if (!element) return
    const resize = () => setWidth(Math.max(260, element.getBoundingClientRect().width))
    resize()
    if (typeof ResizeObserver === 'undefined') {
      window.addEventListener('resize', resize)
      return () => window.removeEventListener('resize', resize)
    }
    const observer = new ResizeObserver(resize)
    observer.observe(element)
    return () => observer.disconnect()
  }, [])

  const height = 230, left = 60, right = width - 18, top = 18, bottom = height - 36
  const minimum = Math.min(0, ...points.map((point) => point.return_pct))
  const maximum = Math.max(0, ...points.map((point) => point.return_pct))
  const padding = (maximum - minimum) * .12 || 1
  const low = minimum - padding, high = maximum + padding
  const y = (value) => bottom - (value - low) / (high - low) * (bottom - top)
  const firstDay = Date.parse(points[0]?.date), lastDay = Date.parse(points.at(-1)?.date)
  const x = (point) => points.length === 1 ? (left + right) / 2
    : left + (Date.parse(point.date) - firstDay) / (lastDay - firstDay || 1) * (right - left)
  const line = points.map((point, index) => `${index ? 'L' : 'M'}${x(point)},${y(point.return_pct)}`).join(' ')
  const tickIndices = [...new Set([0, ...(width > 520 ? [Math.floor((points.length - 1) / 2)] : []), points.length - 1])].filter((index) => index >= 0)

  function inspect(event) {
    const bounds = event.currentTarget.getBoundingClientRect()
    const cursor = (event.clientX - bounds.left) / bounds.width * width
    let nearest = 0
    for (let index = 1; index < points.length; index++) {
      if (Math.abs(x(points[index]) - cursor) < Math.abs(x(points[nearest]) - cursor)) nearest = index
    }
    setSelectedIndex(nearest)
  }

  return <section className="history-panel demo-return-panel" aria-labelledby="portfolio-return-title">
    <div className="demo-return-heading"><div><h2 id="portfolio-return-title">Portfolio return history</h2><span>Open + closed trades · daily snapshots</span></div>
      <strong className={tone(portfolio.total_return_pct)} aria-label={`Whole portfolio return ${formatReturnPercent(portfolio.total_return_pct)}`}>{formatReturnPercent(portfolio.total_return_pct)}</strong>
    </div>
    <div className="demo-return-chart-canvas" ref={canvas}>
      {!points.length ? <p className="demo-return-empty">Your return history starts after your first filled trade.</p> : <>
        <div className="demo-return-readout" aria-live="polite"><span>{date(current.date)}</span><strong className={tone(current.return_pct)}>{formatReturnPercent(current.return_pct)}</strong></div>
        <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Whole portfolio return history" onPointerMove={inspect} onPointerLeave={() => setSelectedIndex(null)}>
          <title>Whole portfolio percentage return from recorded daily snapshots</title>
          <defs><linearGradient id={gradient} gradientUnits="userSpaceOnUse" x1="0" y1={top} x2="0" y2={bottom}>
            <stop offset={`${(y(0) - top) / (bottom - top) * 100}%`} stopColor="var(--myalgo-pnl-profit-mark)" />
            <stop offset={`${(y(0) - top) / (bottom - top) * 100}%`} stopColor="var(--myalgo-pnl-loss-mark)" />
          </linearGradient></defs>
          {[high, (high + low) / 2, low].map((value) => <g key={value} className="demo-return-grid"><line x1={left} x2={right} y1={y(value)} y2={y(value)} /><text x={left - 9} y={y(value) + 4} textAnchor="end">{value.toFixed(1)}%</text></g>)}
          <line className="demo-return-zero" x1={left} x2={right} y1={y(0)} y2={y(0)} />
          {points.length > 1 && <path d={`${line} L${x(points.at(-1))},${y(0)} L${x(points[0])},${y(0)} Z`} fill={`url(#${gradient})`} opacity=".1" />}
          {points.length > 1 && <path d={line} fill="none" stroke={`url(#${gradient})`} strokeWidth="2.5" strokeLinejoin="round" />}
          {tickIndices.map((index) => <text className="demo-return-date" key={index} x={x(points[index])} y={height - 10} textAnchor={points.length === 1 ? 'middle' : index === 0 ? 'start' : index === points.length - 1 ? 'end' : 'middle'}>{date(points[index].date)}</text>)}
          {current && <><line className="demo-return-cursor" x1={x(current)} x2={x(current)} y1={top} y2={bottom} /><circle cx={x(current)} cy={y(current.return_pct)} r="5" fill={current.return_pct < 0 ? 'var(--myalgo-pnl-loss-mark)' : current.return_pct > 0 ? 'var(--myalgo-pnl-profit-mark)' : '#8e82a3'}><title>{date(current.date)}: {formatReturnPercent(current.return_pct)}</title></circle></>}
        </svg>
        {points.length > 1 ? <input className="demo-return-inspector" type="range" min="0" max={points.length - 1} step="1" value={selected} aria-label="Inspect portfolio return history" aria-valuetext={`${date(current.date)}: ${formatReturnPercent(current.return_pct)}`} onChange={(event) => setSelectedIndex(Number(event.target.value))} />
          : <p className="demo-return-note">Tracking starts here. More points appear as new days are recorded.</p>}
      </>}
    </div>
    <InfoDisclosure title="How this return is measured"><p>Combined realized and unrealized P&amp;L divided by the total entry value of all filled trades. Quantities count; pending and cancelled orders do not. This measures return on traded entry value, without compounding or assuming a cash balance.</p><p>Each day keeps the latest observed portfolio return. Earlier daily valuations were not recorded, so history starts with your first snapshot. Saved quotes may be stale until prices are refreshed.</p></InfoDisclosure>
  </section>
}
