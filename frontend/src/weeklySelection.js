export const isWeeklySelection = (report) => ['weekly_top5_win_rate_v1', 'weekly_top5_win_rate_v2'].includes(report?.selection_policy)
export const includesBreakEven = (report) => report?.win_rate_basis === 'profit_or_net_breakeven'
export const priorWinRateHelp = (report) => includesBreakEven(report)
  ? 'Profitable plus net break-even earlier completed trades, divided by all earlier completed trades, times 100. Only trades closed before the signal count. Break-even means zero net profit after configured costs. A trade that loses money after fees, slippage or a price gap still counts as a loss. This is a past non-loss rate, not a forecast.'
  : 'The percentage of earlier completed trades that made a net profit, using only results known before this signal. This saved scan uses the earlier definition: break-even trades count in the total but are not wins.'

export function sortWeeklySignals(signals, sortBy = 'win_rate') {
  const holding = typeof sortBy === 'object' ? !!sortBy.holding : sortBy === 'holding'
  const winRate = typeof sortBy === 'object' ? !!sortBy.win_rate : sortBy === 'win_rate'
  if (!holding && !winRate) return [...signals]
  const hold = (row) => typeof row.average_holding_sessions === 'number' && Number.isFinite(row.average_holding_sessions) ? row.average_holding_sessions : Infinity
  const rank = (a, b) => (b.win_rate_pct ?? -Infinity) - (a.win_rate_pct ?? -Infinity)
    || (b.closed_trades ?? 0) - (a.closed_trades ?? 0)
    || (b.profit_factor ?? 0) - (a.profit_factor ?? 0)
    || (a.signal_date || '').localeCompare(b.signal_date || '')
    || a.symbol.localeCompare(b.symbol)
  return [...signals].sort((a, b) => (holding ? hold(a) - hold(b) : 0) || (winRate ? rank(a, b) : 0))
}
