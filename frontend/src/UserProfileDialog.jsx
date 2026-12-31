import DismissibleNotice from './DismissibleNotice.jsx'
import { useEffect, useRef, useState } from 'react'
import { removeUserAvatar, updateUserProfile, uploadUserAvatar } from './userProfileApi.js'
import './user-profile.css'

const MAX_FILE_SIZE = 2 * 1024 * 1024
const PHOTO_TYPES = new Set(['image/jpeg', 'image/png', 'image/webp'])

export default function UserProfileDialog({ client, profile, loading, error, onReload, onProfileChange, onSignOut, onSaveReport, reportsBusy, onOpenReports, onClose }) {
  const [currentProfile, setCurrentProfile] = useState(profile)
  const [name, setName] = useState(profile?.display_name || '')
  const [selectedFile, setSelectedFile] = useState(null)
  const [preview, setPreview] = useState('')
  const [nameBusy, setNameBusy] = useState(false)
  const [photoBusy, setPhotoBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [formError, setFormError] = useState('')
  const fileRef = useRef(null)
  const dialogRef = useRef(null)

  useEffect(() => { setCurrentProfile(profile); setName(profile?.display_name || '') }, [profile])
  useEffect(() => {
    const opener = document.activeElement
    dialogRef.current?.querySelector("button:not(:disabled):not([tabindex='-1']),input:not(:disabled):not([tabindex='-1'])")?.focus()
    return () => opener?.focus?.()
  }, [])
  useEffect(() => {
    if (!selectedFile) { setPreview(''); return }
    const url = URL.createObjectURL(selectedFile)
    setPreview(url)
    return () => URL.revokeObjectURL(url)
  }, [selectedFile])
  useEffect(() => {
    function escape(event) { if (event.key === 'Escape' && !nameBusy && !photoBusy) onClose() }
    function trapFocus(event) {
      if (event.key !== 'Tab') return
      const items = [...(dialogRef.current?.querySelectorAll("button:not(:disabled):not([tabindex='-1']),input:not(:disabled):not([tabindex='-1'])") || [])]
      if (!items.length) return
      const firstItem = items[0], lastItem = items[items.length - 1]
      if (event.shiftKey && document.activeElement === firstItem) { event.preventDefault(); lastItem.focus() }
      else if (!event.shiftKey && document.activeElement === lastItem) { event.preventDefault(); firstItem.focus() }
    }
    window.addEventListener('keydown', escape)
    window.addEventListener('keydown', trapFocus)
    return () => { window.removeEventListener('keydown', escape); window.removeEventListener('keydown', trapFocus) }
  }, [nameBusy, photoBusy, onClose])

  const currentAvatar = preview || currentProfile?.avatar_data || currentProfile?.google_avatar_url
  const initials = (currentProfile?.display_name || name || 'M').trim().slice(0, 1).toUpperCase()

  function choosePhoto(event) {
    const file = event.target.files?.[0]
    event.target.value = ''
    setNotice(''); setFormError('')
    if (!file) return
    if (!PHOTO_TYPES.has(file.type)) { setFormError('Choose a JPEG, PNG, or WebP image.'); setSelectedFile(null); return }
    if (file.size > MAX_FILE_SIZE) { setFormError('Choose an image no larger than 2 MB.'); setSelectedFile(null); return }
    setSelectedFile(file)
  }

  async function saveName(event) {
    event.preventDefault()
    setNameBusy(true); setFormError(''); setNotice('')
    try {
      const result = await updateUserProfile(client, name.trim())
      setCurrentProfile(result)
      onProfileChange(result)
      setName(result.display_name)
      setNotice('Your profile name was saved.')
    } catch (err) { setFormError(err.message) }
    finally { setNameBusy(false) }
  }

  async function savePhoto() {
    if (!selectedFile) return
    setPhotoBusy(true); setFormError(''); setNotice('')
    try {
      const result = await uploadUserAvatar(client, selectedFile)
      setCurrentProfile(result)
      onProfileChange(result)
      setSelectedFile(null)
      setNotice('Your profile photo was saved.')
    } catch (err) { setFormError(err.message) }
    finally { setPhotoBusy(false) }
  }

  async function clearPhoto() {
    setPhotoBusy(true); setFormError(''); setNotice('')
    try {
      const result = await removeUserAvatar(client)
      setCurrentProfile(result)
      onProfileChange(result)
      setSelectedFile(null)
      setNotice('Your profile photo was removed.')
    } catch (err) { setFormError(err.message) }
    finally { setPhotoBusy(false) }
  }

  return <div className="profile-scrim" onMouseDown={(event) => { if (event.target === event.currentTarget && !nameBusy && !photoBusy) onClose() }}>
    <section ref={dialogRef} className="profile-dialog" role="dialog" aria-modal="true" aria-labelledby="profile-title" aria-describedby="profile-description">
      <header className="profile-dialog-header"><div><span className="profile-eyebrow">YOUR Spicy Pips ACCOUNT</span><h2 id="profile-title">Profile settings</h2><p id="profile-description">Manage the name and photo shown in your workspace.</p></div><button className="profile-close" type="button" onClick={onClose} disabled={nameBusy || photoBusy} aria-label="Close profile settings">×</button></header>
      {loading ? <div className="profile-loading" role="status"><span className="profile-spinner" />Loading your profile…</div> : error ? <DismissibleNotice><div className="profile-notice profile-error" role="alert">{error}<button type="button" onClick={onReload}>Retry</button></div></DismissibleNotice> : <>
        {formError && <DismissibleNotice><div className="profile-notice profile-error" role="alert">{formError}</div></DismissibleNotice>}
        {notice && <DismissibleNotice><div className="profile-notice profile-success" role="status">{notice}</div></DismissibleNotice>}
        <div className="profile-photo-row"><div className="profile-avatar" aria-label="Profile picture preview">{currentAvatar ? <img src={currentAvatar} alt="Profile" /> : initials}</div><div className="profile-photo-copy"><strong>Profile photo</strong><span>JPEG, PNG, or WebP · up to 2 MB</span><div className="profile-photo-actions"><button className="profile-secondary-button" type="button" onClick={() => fileRef.current?.click()} disabled={photoBusy}>{selectedFile ? 'Choose another' : 'Choose photo'}</button>{selectedFile && <button className="profile-primary-button" type="button" onClick={savePhoto} disabled={photoBusy}>{photoBusy ? 'Saving photo…' : 'Save photo'}</button>}{selectedFile && <button className="profile-quiet-button" type="button" onClick={() => setSelectedFile(null)} disabled={photoBusy}>Cancel</button>}{!selectedFile && currentProfile?.avatar_data && <button className="profile-quiet-button" type="button" onClick={clearPhoto} disabled={photoBusy}>{photoBusy ? 'Removing…' : 'Remove photo'}</button>}</div><input ref={fileRef} className="profile-file-input" type="file" accept="image/jpeg,image/png,image/webp" onChange={choosePhoto} aria-label="Choose a profile photo" tabIndex={-1} /></div></div>
        <form className="profile-form" onSubmit={saveName}><label htmlFor="profile-display-name">Display name</label><input id="profile-display-name" value={name} onChange={(event) => { setName(event.target.value); setFormError(''); setNotice('') }} maxLength={80} autoComplete="name" required /><div className="profile-field-help">This name appears beside your avatar in Spicy Pips.</div><label htmlFor="profile-email">Google account email</label><input id="profile-email" value={profile?.email || ''} readOnly disabled /><div className="profile-field-help">Email is managed by Google and cannot be changed here.</div><label htmlFor="profile-provider">Sign-in method</label><input id="profile-provider" value="Google" readOnly disabled /><div className="profile-form-actions"><button className="profile-primary-button" type="submit" disabled={nameBusy || !name.trim() || name.trim() === profile?.display_name}>{nameBusy ? 'Saving…' : 'Save name'}</button><button className="profile-secondary-button" type="button" onClick={onClose} disabled={nameBusy || photoBusy}>Cancel</button></div></form>
      </>}
        <section className="profile-workspace-actions" aria-label="Private workspace actions"><div><h3>My market workspace</h3><p>Save a private snapshot or open reports saved to your account.</p></div><div className="profile-workspace-buttons"><button className="profile-secondary-button" type="button" onClick={onSaveReport} disabled={reportsBusy}>{reportsBusy ? 'Saving snapshot…' : 'Save market snapshot'}</button><button className="profile-secondary-button" type="button" onClick={onOpenReports}>My saved reports</button></div></section>
      <footer className="profile-dialog-footer"><span>Private profile · Only your account can access its saved photo.</span><button className="profile-signout-button" type="button" onClick={onSignOut} disabled={nameBusy || photoBusy}>Sign out</button></footer>
    </section>
  </div>
}
