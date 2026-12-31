export default function WeeklyBenchmarks({ settings }) {
  if (!settings) return null
  const rows = [
    ['Universe', 'Nifty Total Market · Nifty 750'],
    ['Signal', 'Qualifies under the breakout strategy'],
    ['Prior win rate', `More than ${settings.win_rate_above}%`],
    ['Win-rate calculation', '(Profitable + net break-even closed trades) ÷ all prior closed trades × 100'],
    ['Prior profit factor', `More than ${settings.profit_factor_above}`],
    ['Completed historical trades', `At least ${settings.min_closed_trades}, closed before the signal`],
    ['Reward / risk', `At least ${settings.reward_risk}R`],
    ['History', `${settings.years} years maximum; shorter available history is labelled`],
    ['Break-even stop', settings.strategy?.breakeven_at_half_target === false ? 'Off · initial stop remains in place' : 'On · move stop to entry at halfway to target'],
    ['Target extension', settings.strategy?.target_shift_after_first_target ? 'On · extend at 80%; exit on return after original target is reached' : 'Off · exit at the first target'],
    ['Weekly selection', 'Up to five qualifying signals per Monday–Sunday week'],
    ['Average holding time', 'Shown in trading sessions; no holding-time cutoff'],
    ['Simulation costs', `${settings.fee_bps} bps fees per side · ${settings.slippage_bps} bps slippage per fill`],
  ]
  return <details className="history-advanced high-probability-note weekly-benchmarks">
    <summary>Selection benchmarks</summary>
    <div className="history-table-scroll"><table className="history-table"><thead><tr><th>Benchmark</th><th>Required</th></tr></thead><tbody>{rows.map(([label, value]) => <tr key={label}><th scope="row">{label}</th><td>{value}</td></tr>)}</tbody></table></div>
    <p>Ranked by highest historical win rate, then more completed trades, higher profit factor, earlier signal date, and stock symbol. Statistics use only trades closed before each signal. Five years is preferred; coverage falls back to three, two, or one year, then available usable history. Fewer than five appear when fewer qualify.</p>
  </details>
}
