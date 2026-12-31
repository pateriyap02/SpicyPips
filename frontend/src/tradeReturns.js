export const entryValue = (trade) => {
  const price = Number(trade.entry_price), quantity = Number(trade.quantity)
  return Number.isFinite(price) && price > 0 && Number.isFinite(quantity) && quantity > 0
    ? price * quantity : null
}

export const returnPercent = (pnl, basis) => pnl != null && Number.isFinite(Number(pnl)) && basis > 0
  ? Number(pnl) / basis * 100 : null

export const tradeReturnPercent = (trade, field = 'net_pnl') => returnPercent(trade[field], entryValue(trade))

export function sumTradeReturnPercent(trades) {
  let total = 0
  for (const trade of trades.filter((item) => item.status === 'closed')) {
    const value = tradeReturnPercent(trade)
    if (value == null) return null
    total += value
  }
  return total
}

export function realizedReturnCurve(trades) {
  const byDate = new Map()
  for (const trade of trades.filter((item) => item.status === 'closed')) {
    const value = tradeReturnPercent(trade)
    if (value == null || !trade.exit_date) return []
    byDate.set(trade.exit_date, (byDate.get(trade.exit_date) || 0) + value)
  }
  let cumulative = 0, peak = 0
  return [...byDate].sort(([a], [b]) => a.localeCompare(b)).map(([date, value]) => {
    cumulative += value
    peak = Math.max(peak, cumulative)
    return { date, cumulative_return_pct: cumulative, drawdown_pct: peak - cumulative }
  })
}

// Repeated entries count separately; this measures return on traded entry value,
// rather than assuming a portfolio balance or compounding overlapping trades.
export function totalEntryValue(trades, status = 'closed') {
  let total = 0
  for (const trade of trades.filter((item) => item.status === status)) {
    const value = entryValue(trade)
    if (value == null) return null
    total += value
  }
  return total
}

export const formatReturnPercent = (value) => value == null || !Number.isFinite(value) ? '—'
  : `${value > 0 ? '+' : value < 0 ? '−' : ''}${new Intl.NumberFormat('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(Math.abs(value))}%`
