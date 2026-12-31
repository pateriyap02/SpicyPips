export default function InfoDisclosure({ title = 'Details', children }) {
  return <details className="compact-info"><summary>{title}<span aria-hidden="true">⌄</span></summary><div className="compact-info-content">{children}</div></details>
}
