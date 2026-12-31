import { createContext, useContext } from 'react'

export const StockActionsContext = createContext(null)

export function StockBuyButton({ symbol, stock, onBuy, children = 'Buy' }) {
  const buy = useContext(StockActionsContext)
  if (!onBuy && !buy) return null
  return <button type="button" className="stock-buy-button" aria-label={symbol ? `Buy ${symbol} in demo` : undefined}
    onClick={() => onBuy ? onBuy(stock || { symbol }) : buy(symbol)}>{children}</button>
}
