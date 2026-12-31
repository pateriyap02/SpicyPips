import InfoDisclosure from './InfoDisclosure.jsx'
import DismissibleNotice from './DismissibleNotice.jsx'
import { StockBuyButton } from './StockActions.jsx'
import { riskStopLoss } from './tradeStops.js'
import TradeStatus from './TradeStatus.jsx'
import { useCallback, useEffect, useRef, useState } from 'react'
import HistoricalTradeChart from './HistoricalTradeChart.jsx'
import HighProbabilityTrades from './HighProbabilityTrades.jsx'
import InfoHelp from './InfoHelp.jsx'
import StockLogo from './StockLogo.jsx'
import StockName from './StockName.jsx'
import { formatReturnPercent, returnPercent, totalEntryValue, tradeReturnPercent, sumTradeReturnPercent, realizedReturnCurve } from './tradeReturns.js'
import { holdingDays, totalHoldingDays } from './holdingDays.js'
import './history.css'

const number = (value, digits = 2) => value == null ? '—' : new Intl.NumberFormat('en-IN', { maximumFractionDigits: digits, minimumFractionDigits: digits }).format(value)
const rupees = (value) => value == null ? '—' : `${value < 0 ? '−' : ''}₹${number(Math.abs(value))}`
const date = (value) => value ? new Date(value.includes('T') ? value : value.slice(0, 10) + 'T12:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'Asia/Kolkata' }) : '—'
const setup = (value = '') => value.includes('6.1') ? 'Resistance breakout' : value.includes('bullish retest') ? 'Bullish retest' : value.includes('6.3') ? 'Support breakout' : 'Continuation breakout'
const historyHelp = {
  'Holding days': 'Calendar days from entry to exit, including weekends and holidays. Open trades count through their saved last-price date. A same-day trade is zero days; pending and skipped signals have no holding period.',
  'Total holding days': 'The sum of calendar holding days for all entered trades in this stock’s saved report, including open trades through their saved last-price date. Overlapping trades count separately. Pending and skipped signals are excluded.',
  'Net return %': 'The algebraic sum of every completed trade’s entry-relative percentage return after configured fees and slippage. Gains add and losses subtract: +10% − 4% + 3% = +9%. Open, pending and skipped trades are excluded. This is a sum, not a compounded portfolio return.',
  'Win rate': 'The percentage of completed trades that made money after the chosen costs. For example, 40% means 4 wins out of 10 completed trades. Losing and break-even trades both count in the total. This does not predict the next trade.',
  'Profit factor': 'Total money gained on winning trades divided by total money lost on losing trades, after the chosen costs. For example, 2 means ₹2 gained for every ₹1 lost. Above 1 means the completed trades gained overall. A dash means the ratio cannot be calculated, including when there are no losing trades.',
  'Planned reward / risk': 'The planned gain from entry to target compared with the planned loss from entry to the initial stop. For example, 2R means aiming for ₹2 of gain for each ₹1 of planned risk. This report averages the ratios using its simulated entry prices. It is a plan, not a promised return.',
  'Realized drawdown %': 'The largest decline, in percentage points, from a previous high in the running sum of completed-trade percentage returns. Open positions are excluded.',
  'Expectancy per trade': 'The average completed-trade gain or loss after costs, measured in units of each trade’s initial risk. Positive means an average gain in this report; negative means an average loss. It is based on past simulated trades.',
  'Average win / loss': 'The average size of a winning trade divided by the average size of a losing trade, after costs. For example, 2× means the average win was twice the average loss. This is different from profit factor, which compares the totals.',
  'Average holding time': 'The average number of trading sessions that completed trades stayed open. Weekends and exchange holidays are not trading sessions.',
  'Open unrealized return %': 'The price gain or loss on still-open trades divided by their combined entry value (entry price × shares), times 100. This is before exit costs and excludes completed trades.',
  'Ambiguous outcomes': 'The number of completed trades where a daily candle touched levels in an order the data cannot show. The report follows the chosen stop-first or target-first rule for these cases.',
  'Signal / setup': 'The signal date is the completed trading day when the rules found a possible trade. The setup describes the price pattern that qualified. Finding a signal does not mean a buy order was placed.',
  'Entry': 'The simulated buy price and date. Historical analysis uses the next trading session’s opening price, adjusted for your chosen slippage. A dash means no entry happened.',
  'Stop / target': 'The stop is the planned lower exit if the trade goes against you. The target is the planned higher exit to take a gain. These levels can change only when the selected break-even or target-extension rules apply. Gaps can make an actual exit different.',
  'Exit': 'The simulated sale price and date when a stop or target rule closed the trade, including the chosen slippage. A dash means the trade has not closed, or no entry was made.',
  'Status': 'Closed means the trade finished. Open means it had entered but had not finished by the report’s end. Pending means the data has no later session for an entry. Skipped means the rules did not allow an entry.',
  'Closed': 'Trades with both a simulated entry and a completed exit. Only these trades are used for realized win rate, profit factor, and completed profit or loss.',
  'Shares': 'The number of shares simulated for this trade. Increasing shares changes the rupee profit, loss, fees, and risk amounts.',
  'Initial risk': 'The simulated entry-to-initial-stop distance multiplied by the number of shares. This is the report’s reference amount for 1R. A gap or trading costs can make a loss larger than this planned amount.',
  'Break-even stop': 'When enabled, reaching halfway to the first target moves the stop to the entry price. Break-even refers to the price before costs; fees, slippage, or a price gap can still leave a loss.',
  'Target extension': 'When enabled, reaching 80% of the original entry-to-target distance extends the target to the next eligible resistance or 2R and enables a separate exit on a return to the original target. After the original target is reached, a return to it closes the trade, independently of the halfway break-even switch. A gap through the target-return exit level fills at the opening price. The risk stop can move only to entry when break-even activates.',
  'Fees': 'The estimated trading charges included for this simulated trade. Your chosen rate applies to both the entry value and the exit value. These estimates may differ from a broker’s complete charges and taxes.',
  'Holding time': 'How many trading sessions this trade stayed open from entry. Weekends and exchange holidays are excluded from the session count.',
  'Signal volume strength': 'Trading activity on the signal day compared with the earlier average. For example, 1.5× means one and a half times that average. It is a measure of activity, not a guarantee of a price rise.',
}

const activeJob = (job) => ['queued', 'running'].includes(job?.state)
const blankForm = { symbol: '', years: 2, quantity: 1, fee_bps: 0, slippage_bps: 0, position_mode: 'independent_signals', same_bar_policy: 'stop_first', strategy: {} }
const exitReason = (trade) => ({ stop: 'Stop loss reached', target: 'Target reached', original_target_return: 'Returned to original target after extension', original_target_return_gap: 'Opened through original target after extension', ambiguous_original_target_return: 'Daily order uncertain · original-target return exit assumed', original_target_stop: 'Returned to original target after extension', original_target_gap: 'Opened through original-target return level', ambiguous_original_target_stop: 'Daily order uncertain · original-target return exit assumed', ambiguous_extended_target: 'Daily order uncertain · extended target assumed first', breakeven_stop: 'Break-even stop reached', breakeven_gap: 'Opened through break-even stop', extended_target: 'Extended target reached', extended_target_gap: 'Opened above extended target', stop_gap: 'Opened below stop loss', target_gap: 'Opened above target', ambiguous_stop: 'Both touched · stop assumed first', ambiguous_target: 'Both touched · target assumed first' })[trade.exit_reason] || ({ prior_position_open: 'An earlier position was still open', next_open_outside_stop_target: 'Next opening price was outside the stop and target' })[trade.skip_reason] || (trade.status === 'pending' ? 'Waiting for a later trading session' : 'Still open at the end of the period')

async function api(path, options = {}, requestMarket) {
  if (requestMarket) return requestMarket(path, options)
  let response
  try { response = await fetch(path, { cache: 'no-store', ...options }) }
  catch (error) { if (error.name === 'AbortError') throw error; throw new Error('The local service cannot be reached. Check the connection and retry.') }
  let data
  try { data = await response.json() } catch { throw new Error('The analysis service is unavailable. Please retry.') }
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'The analysis could not be loaded. Please retry.')
  return data
}

function PnlChart({ points, start }) {
  if (!points.length) return <div className="history-chart-empty">The curve will appear when at least one trade has closed.</div>
  const values = [{ date: start, cumulative_return_pct: 0 }, ...points]
  const W = 800, H = 230, left = 82, right = 24, top = 20, bottom = 39
  const low = Math.min(0, ...values.map((p) => p.cumulative_return_pct)), high = Math.max(0, ...values.map((p) => p.cumulative_return_pct))
  const pad = (high - low || 1) * .15
  const y = (v) => top + (high + pad - v) / (high - low + 2 * pad) * (H - top - bottom)
  const first = Date.parse(values[0].date), last = Date.parse(values.at(-1).date)
  const x = (d) => left + (Date.parse(d) - first) / (last - first || 1) * (W - left - right)
  const path = values.map((p, i) => `${i ? 'H' : 'M'}${x(p.date)} ${i ? 'V' : ''}${y(p.cumulative_return_pct)}`).join(' ')
  const color = values.at(-1).cumulative_return_pct < 0 ? 'var(--myalgo-pnl-loss-mark)' : 'var(--myalgo-pnl-profit-mark)'
  return <svg className="history-pnl-chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Cumulative realized return percentage">
    {[0, .5, 1].map((fraction) => { const value = low + (high - low) * fraction; return <g key={fraction}><line x1={left} x2={W - right} y1={y(value)} y2={y(value)} stroke="#e8edf5" strokeDasharray={value === 0 ? '4 4' : undefined} /><text x={left - 12} y={y(value) + 4} textAnchor="end" fill="#5a687d" fontSize="12">{formatReturnPercent(value)}</text></g> })}
    <path d={path} fill="none" stroke={color} strokeWidth="2.5" strokeLinejoin="round" />
    {points.map((point) => <circle key={point.date} cx={x(point.date)} cy={y(point.cumulative_return_pct)} r="3.5" fill={color}><title>{`${date(point.date)} · ${formatReturnPercent(point.cumulative_return_pct)}`}</title></circle>)}
    <text x={left} y={H - 9} fill="#5a687d" fontSize="12">{date(values[0].date)}</text><text x={W - right} y={H - 9} textAnchor="end" fill="#5a687d" fontSize="12">{date(values.at(-1).date)}</text>
  </svg>
}

function TradeLedger({ trades, analysisId, chartRequest, matchedSignalDate }) {
  const [filter, setFilter] = useState('all')
  const [page, setPage] = useState(() => Math.floor(Math.max(0, trades.findIndex((trade) => trade.signal_date === matchedSignalDate)) / 20) + 1)
  const [expanded, setExpanded] = useState(matchedSignalDate || null)
  const chartCache = useRef(new Map())
  const rows = trades.filter((trade) => filter === 'all' || trade.status === filter)
  const pages = Math.max(1, Math.ceil(rows.length / 20))
  const current = Math.min(page, pages)
  return <section className="history-panel" aria-labelledby="history-ledger-title">
    <div className="history-panel-heading"><div><div className="info-heading-row"><h2 id="history-ledger-title">Trade history <span className="heading-count">{trades.length}</span></h2><InfoHelp title="Trade history">This is the list of every qualifying signal in this saved analysis. Some became trades, some stayed open, and some could not enter. Open Details to see a trade’s prices and chart. These are simulated records, not orders placed for you.</InfoHelp></div><p>Every qualifying signal, including open, pending, and skipped entries.</p></div><label className="history-filter">Show<select aria-label="Filter historical trades" value={filter} onChange={(e) => { setFilter(e.target.value); setPage(1); setExpanded(null) }}><option value="all">All signals</option><option value="closed">Closed trades</option><option value="open">Open trades</option><option value="pending">Pending signals</option><option value="skipped">Skipped entries</option></select></label></div>
    <div className="history-table-scroll"><table className="history-table"><thead><tr>{['Signal / setup', 'Entry', 'Stop / target', 'Exit', 'Status', 'Net return %', 'Holding days'].map((label) => <th key={label} aria-label={label}><span className="info-heading-row"><span>{label}</span><InfoHelp title={label}>{historyHelp[label]}</InfoHelp></span></th>)}<th><span className="history-sr-only">Trade details</span></th></tr></thead><tbody>{rows.slice((current - 1) * 20, current * 20).map((trade) => {
      const key = trade.signal_date
      return <TradeRows key={key} matched={key === matchedSignalDate} trade={trade} analysisId={analysisId} chartCache={chartCache.current} chartRequest={chartRequest} expanded={expanded === key} onToggle={() => setExpanded(expanded === key ? null : key)} />
    })}</tbody></table></div>
    {!rows.length && <div className="t-empty"><strong>No {filter === 'all' ? 'qualifying signals' : `${filter} trades`} in this report.</strong><p>Try another period or stock, or review the strategy settings.</p></div>}
    <div className="table-pagination"><span>{rows.length ? (current - 1) * 20 + 1 : 0}–{Math.min(current * 20, rows.length)} of {rows.length} signals</span><div><button disabled={current <= 1} onClick={() => setPage(current - 1)}>Previous trades</button><span>{current} / {pages}</span><button disabled={current >= pages} onClick={() => setPage(current + 1)}>Next trades</button></div></div>
  </section>
}

function TradeRows({ trade, matched, expanded, onToggle, analysisId, chartCache, chartRequest }) {
  return <><tr className={matched ? 'history-matched-signal' : undefined}><td><strong><time dateTime={trade.signal_date} className="signal-date">{date(trade.signal_date)}</time></strong><small>{setup(trade.scenario)}</small>{matched && <small className="history-selected-signal">Selected high probability signal</small>}</td><td><strong>{rupees(trade.entry_price)}</strong><small>{date(trade.entry_date)}</small></td><td><span >{rupees(riskStopLoss(trade))}</span><small >{rupees(trade.effective_target ?? trade.target)} target{trade.target_shift_activated ? ' · extended' : ''}</small></td><td><strong>{rupees(trade.exit_price)}</strong><small>{date(trade.exit_date)}</small></td><td><TradeStatus trade={trade} />{trade.ambiguous && <small className="history-caution">Both levels touched</small>}{trade.overlaps_prior_trade && <small>Overlapping entry</small>}</td><td className={trade.net_pnl == null ? '' : trade.net_pnl < 0 ? 'negative' : 'positive'}><strong>{formatReturnPercent(tradeReturnPercent(trade))}</strong>{trade.status === 'open' && <small className={trade.unrealized_gross_pnl < 0 ? 'negative' : 'positive'}>{formatReturnPercent(tradeReturnPercent(trade, 'unrealized_gross_pnl'))} unrealized</small>}</td><td><strong>{holdingDays(trade) == null ? '—' : `${number(holdingDays(trade), 0)} days`}</strong>{trade.status === 'open' && <small>Through saved price date</small>}</td><td><button className="history-text-button" aria-label={`Details for signal on ${date(trade.signal_date)}`} aria-expanded={expanded} onClick={onToggle}>{expanded ? 'Hide' : 'Details'}</button></td></tr>
    {expanded && <tr className="history-expanded"><td colSpan={8}><p>{exitReason(trade)}</p><dl><div><dt className="info-metric-label"><span>Shares</span><InfoHelp title="Shares">{historyHelp['Shares']}</InfoHelp></dt><dd>{trade.quantity}</dd></div><div><dt className="info-metric-label"><span>Initial risk</span><InfoHelp title="Initial risk">{historyHelp['Initial risk']}</InfoHelp></dt><dd>{rupees(trade.risk_amount)}</dd></div><div><dt className="info-metric-label"><span>Planned reward / risk</span><InfoHelp title="Planned reward / risk">{historyHelp['Planned reward / risk']}</InfoHelp></dt><dd>{trade.planned_reward_risk == null ? '—' : `${number(trade.planned_reward_risk)}R`}</dd></div><div><dt className="info-metric-label"><span>Break-even stop</span><InfoHelp title="Break-even stop">{historyHelp['Break-even stop']}</InfoHelp></dt><dd>{trade.breakeven_enabled ? trade.breakeven_activated ? `Activated ${date(trade.breakeven_activated_date)}` : 'Enabled · not reached' : 'Off'}</dd></div><div><dt className="info-metric-label"><span>Target extension</span><InfoHelp title="Target extension">{historyHelp['Target extension']}</InfoHelp></dt><dd>{trade.target_shift_enabled ? trade.target_shift_activated ? `Activated ${date(trade.target_shift_activated_date)} · ${rupees(trade.extension_target)}` : `Enabled · ${rupees(trade.extension_target)} at the saved extension trigger` : 'Off'}</dd></div><div><dt className="info-metric-label"><span>Original-target return exit</span><InfoHelp title="Original-target return exit">When this report’s rules support it, target extension enables a separate exit on a return to the original target. The initial risk used for statistics stays fixed.</InfoHelp></dt><dd>{(trade.original_target_exit_activated || trade.original_target_stop_activated) ? <>Active · <span >{rupees(trade.target)}</span></> : trade.target_shift_enabled ? 'Not activated in this saved trade' : 'Off'}</dd></div><div><dt className="info-metric-label"><span>Fees</span><InfoHelp title="Fees">{historyHelp['Fees']}</InfoHelp></dt><dd>{rupees(trade.fees)}</dd></div><div><dt className="info-metric-label"><span>Holding days</span><InfoHelp title="Holding days">{historyHelp['Holding days']}</InfoHelp></dt><dd>{holdingDays(trade) == null ? '—' : `${number(holdingDays(trade), 0)} calendar days`}{trade.holding_sessions != null && ` · ${trade.holding_sessions} trading sessions`}</dd></div><div><dt className="info-metric-label"><span>Signal volume strength</span><InfoHelp title="Signal volume strength">{historyHelp['Signal volume strength']}</InfoHelp></dt><dd>{trade.signal?.volume_ratio == null ? '—' : `${number(Number(trade.signal.volume_ratio))}×`}</dd></div></dl><HistoricalTradeChart analysisId={analysisId} trade={trade} cache={chartCache} request={chartRequest} /></td></tr>}
  </>
}

function Breakdowns({ report }) {
  const [group, setGroup] = useState('setup')
  const entries = Object.entries(report[`by_${group}`] || {}).map(([name, item]) => [name, { ...item, net_return_pct: sumTradeReturnPercent(report.trades.filter((trade) => group === 'setup' ? trade.scenario === name : trade.exit_date?.slice(0, group === 'month' ? 7 : 4) === name)) }])
  return <section className="history-panel"><div className="history-panel-heading"><div><div className="info-heading-row"><h2>Performance breakdown</h2><InfoHelp title="Performance breakdown">This groups the same report’s results by price setup, month, or year. Monthly and yearly groups use the date a trade closed. A group with only a few trades may give a very incomplete picture.</InfoHelp></div><p>{group === 'setup' ? 'Compare each setup using the same execution assumptions.' : 'Completed trades grouped by their exit date.'}</p></div><div className="history-tabs" role="group" aria-label="Performance grouping">{['setup', 'month', 'year'].map((value) => <button key={value} aria-pressed={group === value} onClick={() => setGroup(value)}>{value === 'setup' ? 'By setup' : value === 'month' ? 'Monthly' : 'Yearly'}</button>)}</div></div><div className="history-table-scroll"><table className="history-table"><thead><tr><th>{group === 'setup' ? 'Setup' : 'Period'}</th>{['Closed', 'Win rate', 'Net return %', 'Profit factor'].map((label) => <th key={label} aria-label={label}><span className="info-heading-row"><span>{label}</span><InfoHelp title={label}>{historyHelp[label]}</InfoHelp></span></th>)}</tr></thead><tbody>{entries.map(([name, item]) => <tr key={name}><td><strong>{group === 'setup' ? setup(name) : name}</strong></td><td>{item.closed_trades}</td><td>{item.win_rate_pct == null ? '—' : `${number(item.win_rate_pct, 1)}%`}</td><td className={item.net_return_pct == null ? '' : item.net_return_pct < 0 ? 'negative' : 'positive'}>{formatReturnPercent(item.net_return_pct)}</td><td>{number(item.profit_factor)}</td></tr>)}</tbody></table></div>{!entries.length && <p className="history-quiet">No completed trades to group for this period.</p>}</section>
}

function SelectionStatistics({ report }) {
  const context = report.source_context
  const prior = context.prior_statistics || {}
  const settings = context.scan_settings || {}
  const trade = report.trades.find((trade) => trade.signal_date === context.matched_signal_date)
  const signal = { ...trade, ...Object.fromEntries(Object.entries(context.signal_plan || {}).filter(([, value]) => value != null)) }
  return <section className="history-panel" aria-label="High probability scan parameters">
    <div className="history-panel-heading"><div><h2>Trade log from High probability trades</h2>
      <p>Selected signal: {date(context.matched_signal_date)} · {context.profile === 'balanced' ? 'Balanced candidate' : 'Original strategy'}. Same saved strategy and Kite candles as the weekly list.</p>
    </div></div>
    <div className="history-metrics weekly-qualification-metrics" aria-label="Weekly qualifying statistics">
      {[
        ['Prior qualifying win rate', `${number(prior.win_rate_pct, 1)}%`],
        ['Prior profit factor', number(prior.profit_factor)],
        ['Prior closed trades', prior.closed_trades ?? '—'],
        ['Prior average hold', prior.average_holding_sessions == null ? '—' : `${number(prior.average_holding_sessions, 1)} sessions`],
      ].map(([label, value]) => <article key={label}><span>{label}</span><strong>{value}</strong></article>)}
    </div>
    <div className="history-source-context"><p>Selection history: {date(prior.history_from)} – {date(prior.history_through)}. Only trades closed before this signal qualify. {prior.win_rate_basis === 'profit_or_net_breakeven' && 'Qualifying win rate counts profitable and net break-even trades.'}</p>
      {(trade || context.signal_plan) && <p>Signal price ₹{number(signal.signal_price)} · initial stop ₹{number(context.signal_plan?.stop_loss ?? signal.initial_stop_loss ?? signal.stop_loss)} · first target ₹{number(signal.target)} · planned reward/risk {number(prior.reward_risk)}R.</p>}
      {signal.entry_price != null && <p>Historical entry ₹{number(signal.entry_price)} on {date(signal.entry_date)}. The signal price is the earlier daily close; the historical fill uses the next traded session’s open.</p>}
    </div>
    <InfoDisclosure title="Saved scan details"><div className="history-source-context">
      <p>{settings.years}-year history · win rate &gt; {settings.win_rate_above}% · profit factor &gt; {settings.profit_factor_above} · minimum reward/risk {settings.reward_risk}R · fees {report.settings.execution.fee_bps} bps · slippage {report.settings.execution.slippage_bps} bps.</p>
      <p>Performance used to qualify the signal: {number(prior.win_rate_pct, 1)}% win rate · {number(prior.profit_factor)} profit factor · {prior.closed_trades ?? '—'} earlier closed trades.</p>
      {prior.history_from && <p>History used for qualification: {date(prior.history_from)} – {date(prior.history_through)}{prior.history_fallback ? ' · shorter history used' : ''}. Average hold: {number(prior.average_holding_sessions, 1)} trading sessions per completed trade.</p>}
      <p>The full saved outcomes below include later trades through {date(report.period.through)}. Their win rate counts profitable trades only; it is not the earlier weekly qualification rate.</p>
    </div></InfoDisclosure>
  </section>
}

function Report({ report, onDownloadTrades, chartRequest }) {
  const summary = report.summary
  const execution = report.settings.execution
  const totalReturn = sumTradeReturnPercent(report.trades)
  const returnCurve = realizedReturnCurve(report.trades)
  const cards = [
    ['Net return %', formatReturnPercent(totalReturn), `${summary.closed_trades} completed trades · after configured fees`, totalReturn == null ? '' : totalReturn < 0 ? 'negative' : 'positive'],
    ['Win rate', summary.win_rate_pct == null ? '—' : `${number(summary.win_rate_pct, 1)}%`, `${summary.winning_trades} ${summary.winning_trades === 1 ? 'win' : 'wins'} · ${summary.losing_trades} ${summary.losing_trades === 1 ? 'loss' : 'losses'} · ${summary.breakeven_trades} breakeven`],
    ['Profit factor', number(summary.profit_factor), summary.profit_factor == null ? 'Undefined until a losing trade exists' : 'Total net winning P&L ÷ total net losing P&L'],
    ['Total holding days', totalHoldingDays(report.trades) == null ? '—' : `${number(totalHoldingDays(report.trades), 0)} days`, 'Calendar days · overlapping trades counted separately'],
    ['Planned reward / risk', summary.average_planned_reward_risk == null ? '—' : `${number(summary.average_planned_reward_risk)}R`, 'Average using next-session entry fills'],
  ]
  return <div className="history-report" aria-label={`Historical report for ${report.symbol}`}>
    <div className="history-report-heading"><div><span className="t-eyebrow">COMPLETED ANALYSIS · {report.period.years} {report.period.years === 1 ? 'YEAR' : 'YEARS'}</span><div className="info-heading-row"><h2><StockLogo symbol={report.symbol} isin={report.isin} />{report.symbol}{' '}<span>{report.company_name}</span></h2><StockBuyButton symbol={report.symbol} /><InfoHelp title="Historical report">This saved report shows how the selected rules behaved on this stock’s past daily prices. Its stock, dates, fees, slippage, and strategy settings stay fixed when you change the form above. It is a simulation, not a promise of future performance.</InfoHelp></div><p>{date(report.period.from)} – {date(report.period.through)} · Actual candles through {date(report.period.history_through)}</p></div>{onDownloadTrades ? <button className="t-button" type="button" onClick={() => onDownloadTrades(report.id)}>↓ Download trades CSV</button> : <a className="t-button" href={`/api/backtests/${encodeURIComponent(report.id)}/trades.csv`} download>↓ Download trades CSV</a>}</div>
    {report.source_context && <><SelectionStatistics report={report} /><h3 className="history-outcome-scope">All saved outcomes through {date(report.period.through)} · same strategy, later evaluation date</h3></>}
    {report.management_update_required && <DismissibleNotice><div className="history-warning" role="note">This saved report uses earlier exit rules. Run a new analysis to apply the entry-capped stop and separate original-target return exit.</div></DismissibleNotice>}
    {!!report.warnings?.length && <DismissibleNotice><div className="history-warning" role="note">{report.warnings.map((warning) => <p key={warning}>{warning}</p>)}</div></DismissibleNotice>}
    <div className="history-metrics">{cards.map(([label, value, note, tone]) => <article key={label}><span className="info-metric-label"><span>{label}</span><InfoHelp title={label}>{historyHelp[label]}</InfoHelp></span><strong className={tone}>{value}</strong><p>{note}</p></article>)}</div>
    <div className="history-counts">{[
      [summary.signals, 'signals', 'Signal count', 'The number of days when this stock met the selected signal rules. This includes signals that later became open or closed trades, and those still pending or skipped.'],
      [summary.closed_trades, 'closed', 'Closed trades', historyHelp.Closed],
      [summary.open_trades, 'open', 'Open trades', 'Trades that had entered but had not hit an exit rule by the end of the saved daily prices. Their later outcome is not known in this report.'],
      [summary.pending_signals, 'pending', 'Pending signals', 'Signals waiting for a later trading session before a simulated entry can be tested. A signal alone does not count as a completed trade.'],
      [summary.skipped_signals, 'skipped', 'Skipped signals', 'Signals that did not become trades because an entry rule failed, such as a next-session opening price outside the stop and target or an earlier position still being open.'],
      [summary.target_shift_activations || 0, 'target extensions', 'Target extensions', historyHelp['Target extension']],
      [summary.original_target_stop_exits || 0, 'original-target exits', 'Original-target exits', 'After target extension, these trades closed on a return to the original target or a gap through that target-return level.'],
    ].map(([value, label, title, explanation]) => <span key={label}><strong>{value}</strong> {label}<InfoHelp title={title}>{explanation}</InfoHelp></span>)}</div>
    <section className="history-panel"><div className="history-panel-heading"><div><div className="info-heading-row"><h2>Cumulative realized return %</h2><InfoHelp title="Cumulative realized return percentage">This line adds each completed trade’s percentage return after costs on its exit date. Gains increase the running sum and losses decrease it. Its final point matches Net return %. Open trades are excluded; returns are not compounded.</InfoHelp></div><p>{execution.quantity} {execution.quantity === 1 ? 'share' : 'shares'} per trade · {execution.fee_bps} bps fees per side · {execution.slippage_bps} bps slippage per fill</p></div><span className="history-caption">Completed trades only</span></div><PnlChart points={returnCurve} start={report.period.from} /><dl className="history-secondary-metrics"><div><dt className="info-metric-label"><span>Realized drawdown %</span><InfoHelp title="Realized drawdown %">{historyHelp['Realized drawdown %']}</InfoHelp></dt><dd>{formatReturnPercent(totalReturn == null ? null : Math.max(0, ...returnCurve.map((point) => point.drawdown_pct)))}</dd></div><div><dt className="info-metric-label"><span>Expectancy per trade</span><InfoHelp title="Expectancy per trade">{historyHelp['Expectancy per trade']}</InfoHelp></dt><dd>{summary.expectancy_net_r == null ? '—' : `${number(summary.expectancy_net_r)}R`}</dd></div><div><dt className="info-metric-label"><span>Average win / loss</span><InfoHelp title="Average win / loss">{historyHelp['Average win / loss']}</InfoHelp></dt><dd>{summary.payoff_ratio == null ? '—' : `${number(summary.payoff_ratio)}×`}</dd></div><div><dt className="info-metric-label"><span>Average holding time</span><InfoHelp title="Average holding time">{historyHelp['Average holding time']}</InfoHelp></dt><dd>{summary.average_holding_sessions == null ? '—' : `${number(summary.average_holding_sessions, 1)} sessions`}</dd></div><div><dt className="info-metric-label"><span>Open unrealized return %</span><InfoHelp title="Open unrealized return %">{historyHelp['Open unrealized return %']}</InfoHelp></dt><dd>{formatReturnPercent(returnPercent(summary.unrealized_gross_pnl, totalEntryValue(report.trades, 'open')))}</dd></div><div><dt className="info-metric-label"><span>Ambiguous outcomes</span><InfoHelp title="Ambiguous outcomes">{historyHelp['Ambiguous outcomes']}</InfoHelp></dt><dd>{summary.ambiguous_closed_trades}</dd></div></dl></section>
    <TradeLedger trades={report.trades} analysisId={report.id} chartRequest={chartRequest} matchedSignalDate={report.source_context?.matched_signal_date} />
    <Breakdowns report={report} />
    <section className="history-panel info-card"><div className="info-card-corner"><InfoHelp title="Execution assumptions and strategy settings">These are the rules used to turn past daily prices into simulated entries and exits. The settings include costs, overlapping trades, stop/target assumptions, and the signal checks. They explain how the report was calculated and can change the result.</InfoHelp></div><details className="history-assumptions"><summary>Execution assumptions &amp; strategy settings</summary><p>Signals are confirmed at the daily close. Entries use the next traded session’s opening price. The break-even switch moves the stop to entry halfway to the first target. The target-extension switch extends the target and enables a separate exit on a return to the original target; returning to that level closes the trade. Gaps fill at the opening price. Saved reports retain the management version used to calculate them. An opening price outside the initial levels skips the entry.</p><p>{execution.position_mode === 'one_position' ? 'Only one position can be open at a time.' : 'Every signal is evaluated independently; trades may overlap.'} When stop and target touch on the same day, {execution.same_bar_policy === 'stop_first' ? 'the stop is assumed to happen first' : 'the target is assumed to happen first'}. Ambiguous outcomes are flagged in the ledger.</p><p>Open and pending trades are excluded from realized profitability. Drawdown uses realized P&amp;L and excludes fluctuations in open positions. These statistics do not model portfolio capital, compounded returns, dividends, or historical index membership.</p><p>{report.period.downloaded_candles} candles downloaded · {report.period.required_warmup_bars} earlier candles required for indicators · {report.period.eligible_sessions} eligible sessions.</p><dl className="history-settings">{Object.entries(report.settings.strategy).map(([name, value]) => <div key={name}><dt>{name.replaceAll('_', ' ')}</dt><dd>{String(value)}</dd></div>)}</dl><p>Profit factor compares total net winning P&amp;L to total net losing P&amp;L. Average win / loss compares the average sizes. Undefined ratios appear as a dash. Fees are estimates and do not reproduce a full broker tax schedule.</p></details></section>
  </div>
}

function LinkedScanReport({ identifier, requestMarket, downloadPrivate, onClose }) {
  const [report, setReport] = useState(null)
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  const target = useRef(null)
  const chartRequest = useCallback((path, options) => api(path, options, requestMarket), [requestMarket])
  useEffect(() => {
    const controller = new AbortController()
    api(`/api/backtests/${encodeURIComponent(identifier)}/result`, { signal: controller.signal }, requestMarket)
      .then((value) => { if (!controller.signal.aborted) { setReport(value); setError('') } })
      .catch((err) => { if (err.name !== 'AbortError') setError(err.message) })
    return () => controller.abort()
  }, [identifier, requestMarket, retry])
  useEffect(() => {
    if (!report) return
    target.current?.focus({ preventScroll: true })
    target.current?.scrollIntoView?.({ behavior: 'smooth', block: 'start' })
  }, [report])
  async function download(identifier) {
    try {
      const blob = await downloadPrivate(`/api/backtests/${encodeURIComponent(identifier)}/trades.csv`)
      const url = URL.createObjectURL(blob), link = document.createElement('a')
      link.href = url; link.download = `weekly-signal-${report.symbol}-trades.csv`
      document.body.append(link); link.click(); link.remove()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (err) { setError(err.message) }
  }
  return <section className="history-linked-report" aria-label="Weekly signal trade logs" ref={target} tabIndex={-1}>
    <div className="history-panel-heading"><div><h2>Weekly signal trade logs</h2><p>Same saved strategy, prices and selection statistics as the weekly signal. Independent analysis settings below stay separate.</p></div><button type="button" className="t-button" onClick={onClose}>Close weekly logs</button></div>
    {error && <DismissibleNotice><div className="t-alert" role="alert">{error}<button type="button" onClick={() => setRetry((value) => value + 1)}>Retry weekly logs</button></div></DismissibleNotice>}
    {report ? <Report report={report} chartRequest={chartRequest} onDownloadTrades={downloadPrivate ? download : null} /> : !error && <p className="history-quiet" role="status">Loading weekly signal logs…</p>}
  </section>
}

export default function HistoricalAnalysis({ initialSymbol = '', initialJobId = '', onConnection, requestMarket, downloadPrivate }) {
  const [options, setOptions] = useState(null)
  const [form, setForm] = useState(blankForm)
  const [analysisExpanded, setAnalysisExpanded] = useState(true)
  const [stockQuery, setStockQuery] = useState('')
  const [jobs, setJobs] = useState([])
  const [job, setJob] = useState(null)
  const [report, setReport] = useState(null)
  const [loading, setLoading] = useState(true)
  const [starting, setStarting] = useState(false)
  const [error, setError] = useState('')
  const [pollError, setPollError] = useState('')
  const [reload, setReload] = useState(0)
  const [linkedLog, setLinkedLog] = useState(null)
  const reportTarget = useRef(null)
  const restoreForm = useRef(false)
  const mounted = useRef(true)
  const busy = starting || activeJob(job)
  const chartRequest = useCallback((path, options) => api(path, options, requestMarket), [requestMarket])
  const stockMatches = [...(options?.stocks || [])].filter((stock) =>
    `${stock.symbol} ${stock.company_name}`.toLowerCase().includes(stockQuery.trim().toLowerCase()))
    .sort((a, b) => a.symbol.localeCompare(b.symbol))
  const reportLoading = job?.state === 'complete' && report?.id !== job.id
  const reportMatches = report && form.symbol === report.symbol && form.years === report.period.years
    && Object.entries(report.settings.execution).every(([key, value]) => form[key] === value)
    && Object.entries(report.settings.strategy).every(([key, value]) => form.strategy[key] === value)

  useEffect(() => { mounted.current = true; return () => { mounted.current = false } }, [])

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true); setError('')
    Promise.all([api('/api/backtests/options', { signal: controller.signal }, requestMarket), api('/api/backtests', { signal: controller.signal }, requestMarket)])
      .then(([choices, recent]) => {
        if (controller.signal.aborted) return
        const independent = recent.jobs.filter((item) => item.report_origin !== 'weekly_scan')
        const linked = initialJobId && recent.jobs.find((item) => item.id === initialJobId && item.report_origin === 'weekly_scan')
        if (linked) setLinkedLog({ id: linked.id, revision: 0 })
        setOptions(choices); setJobs(independent); setStockQuery('')
        const saved = initialJobId && !linked ? independent.find((item) => item.id === initialJobId) || { id: initialJobId } : independent.find((item) => activeJob(item)) || independent.find((item) => !initialSymbol || item.symbol === initialSymbol)
        const symbol = initialSymbol || saved?.symbol || choices.stocks[0]?.symbol || ''
        setForm({ ...blankForm, ...choices.defaults, symbol, years: saved?.symbol === symbol && saved.years ? saved.years : choices.default_years, strategy: { ...choices.strategy_defaults } })
        if (saved) { restoreForm.current = !!initialJobId || !initialSymbol || saved.symbol === initialSymbol; setJob(saved) }
        else { setJob(null); setReport(null) }
      }).catch((e) => { if (e.name !== 'AbortError') setError(e.message) })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [initialSymbol, initialJobId, reload, requestMarket])

  useEffect(() => {
    if (!job?.id) return
    const controller = new AbortController()
    let timer
    async function poll() {
      try {
        const { job: latest } = await api(`/api/backtests/${encodeURIComponent(job.id)}`, { signal: controller.signal }, requestMarket)
        if (controller.signal.aborted) return
        setJob(latest); setJobs((items) => [latest, ...items.filter((item) => item.id !== latest.id)].slice(0, 20)); setPollError('')
        if (latest.state === 'complete') {
          const result = await api(`/api/backtests/${encodeURIComponent(latest.id)}/result`, { signal: controller.signal }, requestMarket)
          if (controller.signal.aborted) return
          if (result.source_context) {
            setLinkedLog({ id: result.id, revision: 0 }); setReport(null); setJob(null); restoreForm.current = false
            setJobs((items) => items.filter((item) => item.id !== result.id))
            return
          }
          setReport(result)
          if (restoreForm.current) { setForm({ symbol: result.symbol, years: result.period.years, ...result.settings.execution, strategy: { ...result.settings.strategy } }); restoreForm.current = false }
        } else if (activeJob(latest)) {
          timer = setTimeout(poll, 1500)
        }
      } catch (e) {
        if (e.name !== 'AbortError') { setPollError(e.message); timer = setTimeout(poll, 4000) }
      }
    }
    poll()
    return () => { controller.abort(); clearTimeout(timer) }
  }, [job?.id, requestMarket])

  const openHighProbabilityLogs = useCallback((identifier) => {
    setLinkedLog((current) => ({ id: identifier, revision: (current?.revision || 0) + 1 }))
  }, [])

  function update(name, value) { restoreForm.current = false; setForm((current) => ({ ...current, [name]: value })) }
  function updateStrategy(name, value) { restoreForm.current = false; setForm((current) => ({ ...current, strategy: { ...current.strategy, [name]: value } })) }
  function chooseStock(symbol) { update('symbol', symbol); setStockQuery('') }

  async function start(event) {
    event.preventDefault()
    if (busy || stockQuery.trim()) return
    setStarting(true); setError(''); setPollError(''); setReport(null)
    try {
      const result = await api('/api/backtests', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(form) }, requestMarket)
      if (mounted.current) { restoreForm.current = false; setJob(result.job) }
    } catch (e) { if (mounted.current) setError(e.message) }
    finally { if (mounted.current) setStarting(false) }
  }

  async function downloadTrades(identifier) {
    try {
      const blob = await downloadPrivate(`/api/backtests/${encodeURIComponent(identifier)}/trades.csv`)
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url; link.download = `historical-analysis-${report?.symbol || 'trades'}.csv`
      document.body.append(link); link.click(); link.remove()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (err) { setError(err.message || 'The trade ledger could not be downloaded.') }
  }

  return <div className="history-workspace">
    <section className="terminal-title-row history-title"><div><span className="t-eyebrow">ONE STOCK · THE FULL PICTURE</span><h1>Historical analysis<span className="heading-dot">.</span></h1><p>Explore every qualifying trade for a stock you choose, over one, two, three, or five years.</p></div><div className="history-title-actions"><span className="history-data-badge"><span className="connected-dot" />Kite daily history</span></div></section>
    {(error || pollError) && <DismissibleNotice><div className="t-alert" role="alert"><span>{error || pollError}</span>{!options && <button onClick={() => setReload((v) => v + 1)}>Retry loading</button>}{onConnection && <button onClick={onConnection}>Manage connection</button>}{pollError && <small>Reconnecting automatically. Your analysis continues.</small>}</div></DismissibleNotice>}
    {options && <HighProbabilityTrades requestMarket={requestMarket} onOpenAnalysis={openHighProbabilityLogs} />}
    {linkedLog && <LinkedScanReport key={`${linkedLog.id}-${linkedLog.revision}`} identifier={linkedLog.id} requestMarket={requestMarket} downloadPrivate={downloadPrivate} onClose={() => setLinkedLog(null)} />}
    {loading ? <div className="history-panel t-empty" role="status"><span className="spinner" />Loading shortlisted stocks and saved analyses…</div> : options && <>
      <form className="history-panel history-form" onSubmit={start} aria-label="Historical analysis settings">
        <div className="history-form-heading"><div><h2>Build your analysis</h2><p>Only your chosen stock is downloaded, including earlier candles for indicators.</p></div><div className="analysis-heading-actions"><InfoHelp title="Build your analysis">Choose one stock and how many past calendar years to test. The analysis downloads that stock’s daily prices and earlier prices needed by the rules. Your fee, slippage, and trade-management choices apply when you run a new report.</InfoHelp><span className="history-caption">{options.stocks.length} available stocks</span><button type="button" className="t-button high-probability-toggle" aria-label={`${analysisExpanded ? 'Collapse' : 'Expand'} Build your analysis`} aria-expanded={analysisExpanded} aria-controls="analysis-settings-body" onClick={() => setAnalysisExpanded((value) => !value)}>{analysisExpanded ? 'Collapse' : 'Expand'}<svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true" style={{ transform: analysisExpanded ? 'rotate(180deg)' : undefined }}><path d="m5 7 5 5 5-5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg></button></div></div>
        <div id="analysis-settings-body" hidden={!analysisExpanded}>
        <div className="history-manual-search">
          <label htmlFor="manual-stock-search">Search stocks manually</label>
          <div className="history-search-input"><input id="manual-stock-search" type="search" placeholder="Type a stock symbol or company name…" autoComplete="off" value={stockQuery} disabled={busy || !options.stocks.length} aria-describedby="stock-search-help" onChange={(e) => setStockQuery(e.target.value)} onKeyDown={(e) => {
            if (e.key === 'Escape') setStockQuery('')
            if (e.key === 'Enter') {
              e.preventDefault()
              const exact = stockMatches.find((stock) => stock.symbol.toLowerCase() === stockQuery.trim().toLowerCase())
              if (exact || stockMatches.length === 1) chooseStock((exact || stockMatches[0]).symbol)
            }
          }} />{stockQuery && <button type="button" aria-label="Clear stock search" disabled={busy} onClick={() => setStockQuery('')}>Clear</button>}</div>
          <p id="stock-search-help">Search the loaded Nifty Total Market universe and shortlisted stocks. Choose a match below to select it for analysis.</p>
          {stockQuery.trim() && <div className="history-search-results"><p role="status">{stockMatches.length ? `${stockMatches.length} matching ${stockMatches.length === 1 ? 'stock' : 'stocks'}${stockMatches.length > 10 ? ' · showing the first 10; type more to narrow the search' : ''}` : 'No matching stocks. Try another symbol or company name.'}</p>{!!stockMatches.length && <ul aria-label="Matching stocks">{stockMatches.slice(0, 10).map((stock) => <li key={stock.symbol}><button type="button" disabled={busy} onClick={() => chooseStock(stock.symbol)}><StockName symbol={stock.symbol} companyName={stock.company_name} isin={stock.isin} /><small>Select →</small></button></li>)}</ul>}</div>}
        </div>
        <fieldset disabled={busy || !options.stocks.length} className="history-main-controls"><label className="history-stock-label">Stock to analyze<span className="stock-select-with-logo">{form.symbol && <StockLogo symbol={form.symbol} isin={options.stocks.find((stock) => stock.symbol === form.symbol)?.isin} />}<select required aria-label="Stock to analyze" value={form.symbol} onChange={(e) => update('symbol', e.target.value)}><option value="">Choose a stock</option>{[...options.stocks, ...(report && !options.stocks.some((stock) => stock.symbol === report.symbol) ? [{ symbol: report.symbol, company_name: report.company_name + ' (saved report)' }] : [])].sort((a, b) => a.symbol.localeCompare(b.symbol)).map((stock) => <option key={stock.symbol} value={stock.symbol}>{stock.symbol} · {stock.company_name}</option>)}</select></span></label><fieldset className="history-period"><legend>Analysis period</legend><div>{options.years.map((year) => <label key={year} className={form.years === year ? 'selected' : ''}><input type="radio" name="history-years" checked={form.years === year} onChange={() => update('years', year)} value={year} />{year} {year === 1 ? 'year' : 'years'}</label>)}</div></fieldset><button type="submit" className="t-button t-primary history-run" disabled={busy || !!stockQuery.trim() || !options.stocks.some((stock) => stock.symbol === form.symbol)}>{busy ? <><span className="spinner" />Analyzing…</> : 'Run historical analysis'}</button></fieldset>
        {!options.stocks.length && <DismissibleNotice><p className="history-warning">No stocks are available yet. Refresh the market universe to load the available stocks.</p></DismissibleNotice>}
        <details className="history-advanced"><summary>Execution &amp; strategy settings</summary><fieldset disabled={busy} className="history-advanced-grid"><label>Shares per trade<input type="number" min="1" max="1000000" step="1" required value={form.quantity} onChange={(e) => update('quantity', e.target.value === '' ? '' : Number(e.target.value))} /></label><label>Fees per side (bps)<input type="number" min="0" max="1000" step="0.1" required value={form.fee_bps} onChange={(e) => update('fee_bps', e.target.value === '' ? '' : Number(e.target.value))} /></label><label>Slippage per fill (bps)<input type="number" min="0" max="1000" step="0.1" required value={form.slippage_bps} onChange={(e) => update('slippage_bps', e.target.value === '' ? '' : Number(e.target.value))} /></label><label>Overlapping signals<select value={form.position_mode} onChange={(e) => update('position_mode', e.target.value)}><option value="independent_signals">Analyze every signal</option><option value="one_position">One position at a time</option></select></label><label>Stop and target on same day<select value={form.same_bar_policy} onChange={(e) => update('same_bar_policy', e.target.value)}><option value="stop_first">Assume stop first</option><option value="target_first">Assume target first</option></select></label><label>Target reward / risk<input type="number" min="0.1" max="100" step="0.1" required value={form.strategy.reward_risk ?? 1.5} onChange={(e) => updateStrategy('reward_risk', e.target.value === '' ? '' : Number(e.target.value))} /></label><label>Minimum volume strength<input type="number" min="0" max="100" step="0.1" required value={form.strategy.volume_multiple ?? 1.5} onChange={(e) => updateStrategy('volume_multiple', e.target.value === '' ? '' : Number(e.target.value))} /></label><label>Minimum body strength<input type="number" min="0" max="100" step="0.1" required value={form.strategy.body_multiple ?? 1.2} onChange={(e) => updateStrategy('body_multiple', e.target.value === '' ? '' : Number(e.target.value))} /></label></fieldset><p>One basis point is 0.01%. Fees apply to both entry and exit. Slippage adjusts both fills adversely. Volume and body strength compare each signal with its prior average.</p></details>
        <fieldset className="strategy-switches history-strategy-switches" disabled={busy} aria-label="Historical trade management settings"><legend>Trade management for this analysis</legend><label><input type="checkbox" checked={form.strategy.breakeven_at_half_target ?? true} onChange={(e) => updateStrategy('breakeven_at_half_target', e.target.checked)} />Move stop to break-even at 50% of target</label><label><input type="checkbox" checked={form.strategy.target_shift_after_first_target ?? false} onChange={(e) => updateStrategy('target_shift_after_first_target', e.target.checked)} />Extend target at 80% of the original target (next resistance or 2R)</label></fieldset>
        <div className="history-form-note">Next-session entries · {form.position_mode === 'one_position' ? 'One open position' : 'Independent signals, overlaps allowed'} · {form.fee_bps === 0 && form.slippage_bps === 0 ? 'Costs are currently zero — adjust them above for a cost estimate.' : 'Uses your configured costs and slippage.'}</div>
        </div>
      </form>
      <section className="history-logs-workspace history-report-target" aria-labelledby="history-trade-logs-title" ref={reportTarget} tabIndex={-1}>
        <header className="history-trade-logs-header"><div className="info-heading-row"><h2 id="history-trade-logs-title">Historical trade logs</h2><InfoHelp title="Historical trade logs">This section only shows results matching your selected stock, period, execution and strategy settings above. Weekly signal logs open separately and cannot change these selections. Run an analysis after changing settings.</InfoHelp></div><span>{report && reportMatches ? `${report.period.years}-year stock report` : busy ? 'Analysis in progress' : 'Stock history & performance'}</span></header>
      {busy && <section className="scan-progress history-progress" role="status" aria-live="polite"><div className="scan-progress-heading"><span className="spinner" /><strong>{job?.phase === 'analyzing' ? 'Evaluating historical trades' : 'Fetching the selected stock’s history'}</strong></div><p><StockName symbol={job?.symbol || form.symbol} /> · {job?.years || form.years} {(job?.years || form.years) === 1 ? 'year' : 'years'}. You can leave this page; the analysis continues and is restored when you return.</p>{report && <p>The completed report below remains unchanged while the new analysis runs.</p>}</section>}
      {reportLoading && <p className="history-quiet" role="status">Loading the completed report…</p>}
      {report && !busy && !reportLoading && !reportMatches && <DismissibleNotice><div className="history-warning" role="note">Your selections have changed. Run historical analysis to show results for the selected stock and strategy. The previous report is hidden until its settings match.</div></DismissibleNotice>}
      {job?.state === 'failed' && <DismissibleNotice><div className="t-alert" role="alert"><span>{job.message}</span><small>Use Run historical analysis to retry.</small></div></DismissibleNotice>}
      {!!jobs.length && <div className="history-saved"><label>Saved analyses<span className="stock-select-with-logo">{job?.symbol && <StockLogo symbol={job.symbol} />}<select aria-label="Saved analyses" value={job?.id || ''} disabled={busy} onChange={(e) => { const saved = jobs.find((item) => item.id === e.target.value); if (saved) { restoreForm.current = true; setStockQuery(''); setReport(null); setJob(saved) } }}><option value="" disabled>Choose a saved analysis</option>{jobs.map((item) => <option key={item.id} value={item.id}>{item.symbol} · {item.years} {item.years === 1 ? 'year' : 'years'} · {item.state} · {date(item.started_at)}</option>)}</select></span></label><span>Saved reports keep their original stock, period, and settings.</span></div>}
      {report && reportMatches && !busy && !reportLoading ? <Report key={report.id} report={report} chartRequest={chartRequest} onDownloadTrades={downloadPrivate ? downloadTrades : null} /> : !busy && !reportLoading && job?.state !== 'failed' && !pollError ? <section className="history-panel history-welcome"><span className="history-welcome-mark" aria-hidden="true">↗</span><div className="info-heading-row"><h2>Put your setup in perspective.</h2><InfoHelp title="Getting started with historical analysis">Select a stock and a past period, then run the analysis. The report will show the signals, simulated trades, and performance numbers under your chosen settings. No buy or sell order is placed.</InfoHelp></div><p>Search for a stock and choose a period, then run the analysis to see every signal, its outcome, and the numbers behind the strategy.</p><div><span>All qualifying signals</span><span>Profit &amp; risk metrics</span><span>Downloadable ledger</span></div></section> : null}
      </section>
    </>}
  </div>
}
