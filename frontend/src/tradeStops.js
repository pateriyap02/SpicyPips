// The risk stop is separate from the return-to-original-target exit.
// Saved reports from the former raised-stop rule retain their original exit prices.
export function riskStopLoss(trade) {
  const initial = trade.initial_stop_loss ?? trade.stop_loss
  const entry = trade.entry_price ?? trade.entry
  return trade.breakeven_activated && entry != null ? entry : initial
}
