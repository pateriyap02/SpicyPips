const number = (value) => new Intl.NumberFormat('en-IN', { maximumFractionDigits: 1 }).format(value)

export const signalHistoryHelp = 'Average hold is the average number of trading sessions from entry through exit for the same earlier completed trades used in the win rate. Weekends and holidays are excluded; the entry session counts. It is a past average, not a predicted exit date. History starts at five years by default, falls back to three, two, or one year, then the available warmed-up history for newer stocks. “Shorter” means less history was available. Open trades and outcomes after the signal are excluded.'

export default function SignalHistoryCell({ row }) {
  const history = row.history_years_used ? `${row.history_years_used}y history` : row.history_from ? 'Available history' : 'History not recorded'
  return <>
    {row.average_holding_sessions == null ? '—' : `${number(row.average_holding_sessions)} sessions`}
    <small title={row.history_from ? `${row.history_from} – ${row.history_through}${row.average_holding_days == null ? '' : ` · ${number(row.average_holding_days)} calendar days average hold`}` : undefined}>{history}{row.history_fallback ? ' · shorter' : ''}</small>
  </>
}
