import './about.css'
import BrandLogo from './BrandLogo.jsx'
import { setAppTheme, useAppTheme } from './theme.js'

export function ThemeToggle() {
  const theme = useAppTheme()
  const nextTheme = theme === 'dark' ? 'light' : 'dark'
  return <button type="button" className="site-theme-toggle" aria-label={`Switch to ${nextTheme} theme`} title={`Switch to ${nextTheme} theme`} onClick={() => setAppTheme(nextTheme)}>
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {theme === 'dark' ? <><circle cx="12" cy="12" r="4" /><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5" /></> : <path d="M20.8 13A9 9 0 0 1 11 3.2 9 9 0 1 0 20.8 13Z" />}
    </svg>
  </button>
}

export function AboutLink({ active = window.location.pathname === '/about' }) {
  return <a className="about-link" href="/about" aria-current={active ? 'page' : undefined}>About Us</a>
}

export function CoffeeLink() {
  return <a className="site-header-coffee" href={window.location.pathname === '/about' ? '#support' : '/about#support'}>Buy me a coffee</a>
}

export default function SiteHeaderActions({ children, className = '' }) {
  return <div className={`site-header-actions ${className}`.trim()}>{children}<ThemeToggle /><AboutLink /><CoffeeLink /></div>
}

export function SitePageHeader() {
  return <header className="topbar site-page-header">
    <a className="brand" href="/" aria-label="Spicy Pips home"><BrandLogo /></a>
    <SiteHeaderActions />
  </header>
}
