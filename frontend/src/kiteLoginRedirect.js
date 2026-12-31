export function isKiteLoginRedirect(value, callbackValue, location = window.location) {
  if (typeof value !== 'string') return false
  try {
    const url = new URL(value, location.origin)
    if (url.username || url.password || url.hash || url.pathname !== '/api/auth/authorize' || !url.searchParams.get('flow')) return false
    if (url.origin === location.origin) return true
    const local = ['127.0.0.1', 'localhost'].includes(location.hostname)
    if (!local) return false
    if (url.origin === 'http://127.0.0.1:8000') return true
    if (typeof callbackValue !== 'string') return false
    const callback = new URL(callbackValue)
    return url.protocol === 'https:' && callback.protocol === 'https:' && url.origin === callback.origin
      && !callback.username && !callback.password && callback.pathname === '/api/auth/callback'
  } catch {
    return false
  }
}
