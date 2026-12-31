import InfoDisclosure from './InfoDisclosure.jsx'
import DismissibleNotice from './DismissibleNotice.jsx'
import { useEffect, useState } from 'react'
import InfoHelp from './InfoHelp.jsx'
import { isWeeklySelection, includesBreakEven, priorWinRateHelp, sortWeeklySignals } from './weeklySelection.js'
import StockName from './StockName.jsx'
import SignalHistoryCell, { signalHistoryHelp } from './SignalHistoryCell.jsx'

const columnHelp = {"Avg. hold / history": signalHistoryHelp, "Stock": "The stock symbol and company that qualified on this list’s signal date.", "Signal price": "The closing-price reference when the signal qualified. A simulated entry on the next trading day can have a different price.", "Stop / target": "The stop is the planned lower exit if price falls; the target is the planned higher exit for a gain. Sudden price jumps can make a fill worse, and the target may never be reached.", "Prior win rate": "The percentage of earlier completed trades that made a net profit, using only results known before this signal. Break-even trades count in the total but are not wins.", "Prior profit factor": "Total earlier winning money divided by total earlier losing money after costs. A value of 2 means ₹2 gained per ₹1 lost. This uses trades closed before the signal, not its later outcome.", "Reward / risk": "The planned target distance divided by the initial stop distance. A value of 2R means planned gain is twice the initial risk. This measures price distance, not the probability of winning.", "Prior closed trades": "The number of earlier finished trades used for this signal’s win rate and profit factor. A small count makes the percentage less informative.", "Trade logs": "Opens this stock’s historical trades using the settings and prices saved with this scan. The selected signal is highlighted. Changing the filters above does not rewrite these saved logs."}

const number = (value) => value == null ? '—' : new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 }).format(value)
const date = (value) => value ? new Date(`${value.slice(0, 10)}T12:00:00+05:30`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'Asia/Kolkata' }) : '—'

export default function PrescannedTrades({ request, onOpenAnalysis, refreshKey = 0, management, sortBy = 'win_rate' }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [logError, setLogError] = useState('')
  const [openingLog, setOpeningLog] = useState('')
  const [page, setPage] = useState(1)
  useEffect(() => {
    const controller = new AbortController()
    let timer
    async function load() {
      try {
        const query = management && (!management.breakeven_at_half_target || !management.target_shift_after_first_target) ? `?breakeven_at_half_target=${management.breakeven_at_half_target}&target_shift_after_first_target=${management.target_shift_after_first_target}` : ''
        const latest = await request(`/api/backtests/high-probability/prescanned${query}`, { signal: controller.signal })
        if (!controller.signal.aborted) { setData(latest); setError('') }
      } catch {
        if (!controller.signal.aborted) setError('The prescanned list is temporarily unavailable. Retrying automatically.')
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(load, 15000)
      }
    }
    load()
    return () => { controller.abort(); clearTimeout(timer) }
  }, [request, refreshKey, management?.breakeven_at_half_target, management?.target_shift_after_first_target])
  const candidate = data?.report
  const savedStrategy = candidate?.strategy || candidate?.settings?.strategy || {}
  const managementMatches = !management || !candidate || (
    (savedStrategy.breakeven_at_half_target ?? true) === management.breakeven_at_half_target &&
    (savedStrategy.target_shift_after_first_target ?? false) === management.target_shift_after_first_target)
  const report = managementMatches ? candidate : null
  async function openTradeLogs(row) {
    if (openingLog || !report?.snapshot_id || !onOpenAnalysis) return
    const key = `${row.symbol}-${row.signal_date}`
    setOpeningLog(key); setLogError('')
    try {
      const data = await request(`/api/backtests/high-probability/prescanned/${encodeURIComponent(report.snapshot_id)}/stocks/${encodeURIComponent(row.symbol)}/analysis?signal_date=${encodeURIComponent(row.signal_date)}`, { method: 'POST' })
      if (!data.job?.id) throw new Error('The historical trade log could not be opened. Please retry.')
      onOpenAnalysis(data.job.id)
    } catch (err) { setLogError(err.message || 'The historical trade log could not be opened. Please retry.') }
    finally { setOpeningLog('') }
  }
  const rows = sortWeeklySignals(report?.signals || [], sortBy)
  const pages = Math.max(1, Math.ceil(rows.length / 10)), current = Math.min(page, pages)
  return <section className="prescanned-trades" aria-label="Prescanned weekly high probability trades">
    <div className="history-panel-heading prescanned-header"><InfoHelp title="Latest trading-day shortlist">A shared list of this week’s five highest-win-rate qualifying signals, checked through the latest completed trading day. The week starts on Monday; a partial week can change as new signals arrive. The dates show the week covered and how recently it was checked. Zero matches is a completed result; incomplete coverage means some stocks could not be checked.</InfoHelp><div><span className="t-eyebrow">{report && !isWeeklySelection(report) ? 'PRESCANNED · EARLIER SAVED LIST' : 'PRESCANNED · WEEKLY TOP FIVE'}</span><h3>{isWeeklySelection(report) ? 'This week’s top five' : 'Latest trading-day shortlist'} {report && <span className="heading-count">{rows.length}</span>}</h3><p>{report ? isWeeklySelection(report) ? `Week of ${date(report.from_date)} · Checked through ${date(report.through)}` : `Signals from ${date(report.through)} · Updated ${date(report.completed_at)}` : 'The default shortlist is prepared automatically for all users.'}</p></div><span className="history-caption">{report?.settings ? <>Win rate &gt; {report.settings.win_rate_above}% · Profit factor &gt; {report.settings.profit_factor_above} · Reward/risk ≥ {report.settings.reward_risk}R</> : 'Default filters'}</span></div>
    {data?.management_update_required && <DismissibleNotice><p className="history-warning" role="note">This saved list uses earlier exit rules. Use Fetch to recalculate rankings and trade logs with an entry-capped stop and separate target-return exit.</p></DismissibleNotice>}
    {error && <p className="prescanned-note" role="status">{error}</p>}
    {(!data || data.state !== 'ready' || !managementMatches) && <p className="prescanned-note" role="status">{!managementMatches ? 'Use Fetch to prepare the weekly list for these trade-management settings.' : data?.message || 'Loading the prescanned shortlist…'}{data?.job && ` ${data.job.completed || 0} / ${data.job.total || 750} securities checked.`}</p>}
    {logError && <DismissibleNotice><p className="t-alert" role="alert">{logError}</p></DismissibleNotice>}
    {report && <>
      {!isWeeklySelection(report) && <p className="prescanned-note">This earlier list has not yet been refreshed with five-year history, weekly top-five ranking, and holding-period statistics.</p>}
      <InfoDisclosure title="Saved management"><p className="prescanned-note">Saved management: break-even stop {(report.strategy?.breakeven_at_half_target ?? report.settings?.strategy?.breakeven_at_half_target ?? true) ? 'On' : 'Off'} · target extension {(report.strategy?.target_shift_after_first_target ?? report.settings?.strategy?.target_shift_after_first_target ?? false) ? 'On' : 'Off'}.</p></InfoDisclosure>
      <p className="prescanned-note">{report.universe.index || 'Saved universe'} · {report.settings?.years || 5}-year maximum history · {report.analyzed_count} / {report.universe.constituents} securities analyzed · Statistics and average hold use trades closed before each signal. Shorter history is labelled per stock. {includesBreakEven(report) ? 'Prior win rate includes profitable and net break-even outcomes.' : 'Saved prior win rate counts profitable outcomes only.'}</p>
      {report.run_status === 'partial' && <DismissibleNotice><details className="history-warning"><summary>Incomplete coverage: {report.error_count} securities excluded</summary><ul>{report.errors.map((item) => <li key={item.symbol}><StockName symbol={item.symbol} />: {item.reason}</li>)}</ul></details></DismissibleNotice>}
      {!!rows.length && !report.snapshot_id && <p className="prescanned-note">Historical trade logs will be available when this saved shortlist is refreshed.</p>}
      {rows.length ? <><div className="history-table-scroll"><table className="history-table high-probability-table"><thead><tr>{['Stock', 'Signal price', 'Stop / target', 'Prior win rate', 'Prior profit factor', 'Reward / risk', 'Prior closed trades', 'Avg. hold / history', 'Trade logs'].map((label) => <th key={label} aria-label={label}><span>{label}</span><InfoHelp title={label}>{label === 'Prior win rate' ? priorWinRateHelp(report) : columnHelp[label]}</InfoHelp></th>)}</tr></thead><tbody>{rows.slice((current - 1) * 10, current * 10).map((row) => <tr key={`${row.symbol}-${row.signal_date}`}><td><StockName buyable symbol={row.symbol} companyName={row.company_name} isin={row.isin} /></td><td>₹{number(row.signal_price)}</td><td><span >₹{number(row.stop_loss)}</span><small >₹{number(row.target)} target</small></td><td>{number(row.win_rate_pct)}%</td><td>{number(row.profit_factor)}</td><td>{number(row.reward_risk)}R</td><td>{row.closed_trades}</td><td><SignalHistoryCell row={row} /></td><td><button type="button" className="history-text-button high-probability-log-button" title="View historical trade logs" aria-label={`View historical trade logs for ${row.symbol} on ${row.signal_date}`} disabled={!!openingLog || !onOpenAnalysis || !report.snapshot_id} onClick={() => openTradeLogs(row)}>{openingLog === `${row.symbol}-${row.signal_date}` ? 'Opening…' : 'View logs'}</button></td></tr>)}</tbody></table></div><div className="table-pagination"><span>{rows.length} prescanned signals</span><div><button disabled={current <= 1} onClick={() => setPage(current - 1)}>Previous prescanned signals</button><span>{current} / {pages}</span><button disabled={current >= pages} onClick={() => setPage(current + 1)}>Next prescanned signals</button></div></div></> : <div className="t-empty"><strong>No signals met the default filters {isWeeklySelection(report) ? `this week through ${date(report.through)}` : `on ${date(report.through)}`}.</strong><p>The list refreshes automatically. Fewer than five signals are shown when fewer stocks qualify.</p></div>}
    </>}
  </section>
}
