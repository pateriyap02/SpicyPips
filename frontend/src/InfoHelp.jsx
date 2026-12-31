import { useEffect, useId, useLayoutEffect, useRef, useState, useSyncExternalStore } from 'react'
import { createPortal } from 'react-dom'
import './info-help.css'

let activeHelp = null
const subscribers = new Set()
const subscribe = (notify) => { subscribers.add(notify); return () => subscribers.delete(notify) }
const snapshot = () => activeHelp
function showHelp(id) { activeHelp = id; subscribers.forEach((notify) => notify()) }

export default function InfoHelp({ title, children }) {
  const id = useId()
  const open = useSyncExternalStore(subscribe, snapshot, () => null) === id
  const triggerRef = useRef(null)
  const dialogRef = useRef(null)
  const [position, setPosition] = useState({ top: 0, left: 0 })
  const theme = triggerRef.current?.closest('[data-theme]')?.getAttribute('data-theme') || 'light'
  function close(restoreFocus = true) {
    if (activeHelp !== id) return
    showHelp(null)
    if (restoreFocus) triggerRef.current?.focus()
  }
  useEffect(() => () => { if (activeHelp === id) showHelp(null) }, [id])
  useLayoutEffect(() => {
    if (!open) return undefined
    function place() {
      const anchor = triggerRef.current?.getBoundingClientRect()
      const box = dialogRef.current?.getBoundingClientRect()
      if (!anchor || !box) return
      const left = Math.max(12, Math.min(anchor.right - box.width, window.innerWidth - box.width - 12))
      const below = anchor.bottom + 7
      const top = below + box.height <= window.innerHeight - 12 ? below : Math.max(12, anchor.top - box.height - 7)
      setPosition({ top, left })
    }
    place()
    dialogRef.current?.focus({ preventScroll: true })
    window.addEventListener('resize', place)
    window.addEventListener('scroll', place, true)
    return () => { window.removeEventListener('resize', place); window.removeEventListener('scroll', place, true) }
  }, [open])
  useEffect(() => {
    if (!open) return undefined
    function dismiss(event) {
      if (event.type === 'keydown' && event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); close() }
      else if (event.type === 'keydown' && event.key === 'Tab') {
        const controls = [...(dialogRef.current?.querySelectorAll('button, a[href], [tabindex="0"]') || [])]
        if (event.shiftKey && (document.activeElement === controls[0] || document.activeElement === dialogRef.current)) {
          event.preventDefault(); event.stopPropagation(); close()
        } else if (!event.shiftKey && document.activeElement === controls.at(-1)) {
          event.preventDefault(); event.stopPropagation()
          const pageControls = [...document.querySelectorAll('button:not(:disabled), a[href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex="0"]')].filter((el) => !dialogRef.current?.contains(el) && el.getClientRects().length)
          const next = pageControls[pageControls.indexOf(triggerRef.current) + 1]
          close(false); (next || triggerRef.current)?.focus()
        }
      }
      else if (event.type === 'pointerdown'  && !dialogRef.current?.contains(event.target) && !triggerRef.current?.contains(event.target)) close(false)
      else if (event.type === 'focusin' && !dialogRef.current?.contains(event.target) && !triggerRef.current?.contains(event.target)) close(false)
    }
    document.addEventListener('keydown', dismiss, true)
    document.addEventListener('pointerdown', dismiss, true)
    document.addEventListener('focusin', dismiss)
    return () => { document.removeEventListener('keydown', dismiss, true); document.removeEventListener('pointerdown', dismiss, true); document.removeEventListener('focusin', dismiss) }
  }, [open, id])
  return <span className="info-help">
    <button ref={triggerRef} type="button" className="info-help-trigger" aria-label={`Explain ${title}`} title={`Explain ${title}`} aria-haspopup="dialog" aria-expanded={open} onClick={(event) => { event.preventDefault(); event.stopPropagation(); open ? close() : showHelp(id) }}>
      <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9" /><path d="M12 11v6M12 7h.01" /></svg>
    </button>
    {open && createPortal(<div className="info-help-layer" data-theme={theme} onClick={(event) => event.stopPropagation()}>
      <section ref={dialogRef} className="info-help-popover" style={position} data-info-help-dialog role="dialog" aria-modal="false" aria-labelledby={`${id}-title`} aria-describedby={`${id}-content`} tabIndex={-1}>
        <div className="info-help-popover-heading"><h2 id={`${id}-title`}>{title}</h2><button type="button" className="info-help-close" aria-label="Close information" onClick={() => close()}><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18" /></svg></button></div>
        <div id={`${id}-content`} className="info-help-content">{typeof children === 'string' ? <p>{children}</p> : children}</div>
      </section>
    </div>, document.body)}
  </span>
}
