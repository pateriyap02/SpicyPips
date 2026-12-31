import { useEffect, useState } from 'react'

const FIELDS = [
  ['api_key', 'API key', 'From your Angel One SmartAPI app'],
  ['client_code', 'Client code / user ID', 'e.g. A123456'],
  ['pin', 'PIN', 'Your Angel One login PIN'],
  ['totp_secret', 'TOTP secret', 'The secret key shown when enabling TOTP'],
]

export default function AngelOneSettings() {
  const [open, setOpen] = useState(false)
  const [status, setStatus] = useState(null)
  const [form, setForm] = useState({ api_key: '', client_code: '', pin: '', totp_secret: '' })
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')

  const call = async (path, options = {}) => {
    const response = await fetch(path, { cache: 'no-store', ...options })
    const data = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(data.detail || 'Something went wrong. Try again.')
    return data
  }
  useEffect(() => { if (open) call('/api/angelone/status').then(setStatus).catch(() => {}) }, [open])

  const run = async (action) => {
    setBusy(true); setMessage('')
    try { setStatus(await action()); setForm({ api_key: '', client_code: '', pin: '', totp_secret: '' }) }
    catch (error) { setMessage(error.message) } finally { setBusy(false) }
  }
  const save = () => run(() => call('/api/angelone/credentials', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(form) }))
  const connect = () => run(() => call('/api/angelone/connect', { method: 'POST' }))
  const remove = () => run(() => call('/api/angelone/credentials', { method: 'DELETE' }))

  return <>
    <button className="t-button" onClick={() => setOpen(true)}>Angel One</button>
    {open && <div className="angelone-overlay" role="dialog" aria-label="Angel One credentials">
      <div className="angelone-panel">
        <h2>Angel One credentials</h2>
        <p>Saved only on this computer, never uploaded. Used only to log in to Angel One. No orders are placed.</p>
        {status?.configured
          ? <p>{status.connected ? 'Connected' : 'Saved'} for client {status.client_code}.</p>
          : FIELDS.map(([name, label, hint]) => <label key={name}>{label}
              <input type={name === 'client_code' ? 'text' : 'password'} autoComplete="off"
                placeholder={hint} value={form[name]}
                onChange={(e) => setForm({ ...form, [name]: e.target.value })} />
            </label>)}
        {message && <p role="alert">{message}</p>}
        <div className="angelone-actions">
          {!status?.configured && <button className="t-button t-primary" disabled={busy} onClick={save}>Save</button>}
          {status?.configured && !status.connected && <button className="t-button t-primary" disabled={busy} onClick={connect}>Connect</button>}
          {status?.configured && <button className="t-button" disabled={busy} onClick={remove}>Remove</button>}
          <button className="t-button" onClick={() => setOpen(false)}>Close</button>
        </div>
      </div>
    </div>}
  </>
}
