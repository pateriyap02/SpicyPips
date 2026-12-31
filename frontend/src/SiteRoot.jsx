import App from './App.jsx'
import MarketTicker from './MarketTicker.jsx'

export default function SiteRoot() {
  return <>
    <MarketTicker className="site-global-ticker" />
    <App />
  </>
}
