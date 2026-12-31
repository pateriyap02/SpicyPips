import { useSyncExternalStore } from 'react'

export function getAppTheme() {
  try {
    const saved = localStorage.getItem('myalgo-theme') || localStorage.getItem('myalgo-history-theme')
    if (saved === 'dark' || saved === 'light') return saved
    return window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
  } catch {
    return 'light'
  }
}

export function setAppTheme(theme) {
  try {
    localStorage.setItem('myalgo-theme', theme)
    localStorage.setItem('myalgo-history-theme', theme)
  } catch {}
  window.dispatchEvent(new CustomEvent('myalgo-theme-change'))
}

function subscribeToTheme(onChange) {
  const media = window.matchMedia?.('(prefers-color-scheme: dark)')
  window.addEventListener('myalgo-theme-change', onChange)
  window.addEventListener('storage', onChange)
  media?.addEventListener?.('change', onChange)
  return () => {
    window.removeEventListener('myalgo-theme-change', onChange)
    window.removeEventListener('storage', onChange)
    media?.removeEventListener?.('change', onChange)
  }
}

export function useAppTheme() {
  return useSyncExternalStore(subscribeToTheme, getAppTheme)
}
