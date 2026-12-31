import { useEffect, useRef, useState } from 'react'
import './stock-logo.css'

export default function StockLogo({ symbol, isin }) {
  const frame = useRef(null)
  const [nearViewport, setNearViewport] = useState(false)
  const [logoFailed, setLogoFailed] = useState(false)
  const initials = typeof symbol === 'string' && symbol.trim() ? symbol.trim().slice(0, 2) : '—'
  const normalizedIsin = typeof isin === 'string' ? isin.trim().toUpperCase() : ''
  const normalizedSymbol = typeof symbol === 'string' ? symbol.trim().toUpperCase() : ''
  const lookup = /^[A-Z]{2}[A-Z0-9]{9}[0-9]$/.test(normalizedIsin) ? `/api/terminal/company-logo/${normalizedIsin}`
    : !normalizedIsin && /^[A-Z0-9&._-]{1,32}$/.test(normalizedSymbol) ? `/api/terminal/company-logo/by-symbol/${encodeURIComponent(normalizedSymbol)}` : null
  const logoUrl = nearViewport && !logoFailed ? lookup : null

  useEffect(() => {
    if (!frame.current) return undefined
    if (typeof IntersectionObserver === 'undefined') {
      setNearViewport(true)
      return undefined
    }
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) {
        setNearViewport(true)
        observer.disconnect()
      }
    }, { rootMargin: '120px' })
    observer.observe(frame.current)
    return () => observer.disconnect()
  }, [])

  useEffect(() => { setLogoFailed(false) }, [symbol, isin])

  return <span ref={frame} className="stock-avatar" aria-hidden="true">
    {logoUrl
      ? <img className="stock-avatar-logo" src={logoUrl} alt="" loading="lazy" decoding="async" onError={() => setLogoFailed(true)} />
      : <span className="stock-avatar-fallback">{initials}</span>}
  </span>
}
