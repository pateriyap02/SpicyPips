import { Children, isValidElement, useState } from 'react'

function contentKey(children) {
  return Children.toArray(children).map((child) => isValidElement(child)
    ? `${child.props.role || ''}:${child.props.className || ''}:${contentKey(child.props.children)}`
    : String(child)).join('|')
}

export default function DismissibleNotice({ children }) {
  const [dismissed, setDismissed] = useState(null)
  const key = contentKey(children)
  if (dismissed === key) return null
  return <div className="dismissible-notice">{children}<button type="button" className="notice-close" aria-label="Dismiss alert" title="Dismiss alert" onClick={() => setDismissed(key)}>✕</button></div>
}
