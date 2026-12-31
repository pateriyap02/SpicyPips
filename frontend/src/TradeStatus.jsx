import './trade-status.css'

export function exitBadge(trade) {
  if (trade.status !== 'closed') return null
  const reason = (trade.exit_reason || '').replace(/^ambiguous_/, '')
  if (reason.startsWith('original_target_')) return 'TP'
  if (reason.includes('stop') || reason.startsWith('breakeven_')) return 'SL'
  if (['target', 'target_gap', 'extended_target', 'extended_target_gap'].includes(reason)) return 'TP'
  return null
}

export default function TradeStatus({ trade }) {
  const label = exitBadge(trade)
  return label
    ? <span className={`trade-exit-badge ${label === 'SL' ? 'sl' : 'tp'}`} title={label === 'SL' ? 'Stop loss exit' : 'Target price exit'}>{label}</span>
    : <span className={`history-status ${trade.status}`}>{trade.status}</span>
}
