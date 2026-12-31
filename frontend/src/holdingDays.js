export function holdingDays(trade) {
  if (!['open', 'closed'].includes(trade.status)) return null
  if (Number.isInteger(trade.holding_days) && trade.holding_days >= 0) return trade.holding_days
  const end = trade.status === 'closed' ? trade.exit_date : trade.mark_date
  if (!trade.entry_date || !end) return null
  const startDate = Date.parse(`${trade.entry_date.slice(0, 10)}T00:00:00Z`)
  const endDate = Date.parse(`${end.slice(0, 10)}T00:00:00Z`)
  const days = (endDate - startDate) / 86400000
  return Number.isInteger(days) && days >= 0 ? days : null
}

export function totalHoldingDays(trades) {
  let total = 0
  for (const trade of trades.filter((item) => ['open', 'closed'].includes(item.status))) {
    const days = holdingDays(trade)
    if (days == null) return null
    total += days
  }
  return total
}
