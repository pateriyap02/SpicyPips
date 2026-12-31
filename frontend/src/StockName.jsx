import StockLogo from './StockLogo.jsx'
import { StockBuyButton } from './StockActions.jsx'

export default function StockName({ symbol, companyName, isin, children, buyable = false, onBuy }) {
  return <span className="stock-name-label"><StockLogo symbol={symbol} isin={isin} /><span className="stock-name-copy"><strong>{symbol}</strong>{companyName && <small>{companyName}</small>}{children}</span>{buyable && <StockBuyButton symbol={symbol} onBuy={onBuy} />}</span>
}
