import './user-profile.css'

export default function LocalAccountDialog({ session, onSignOut, onSaveReport, reportsBusy, onOpenReports, onClose }) {
  return <div className="profile-scrim" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
    <section className="profile-dialog" role="dialog" aria-modal="true" aria-labelledby="profile-title" aria-describedby="profile-description">
      <header className="profile-dialog-header"><div><span className="profile-eyebrow">YOUR Spicy Pips ACCOUNT</span><h2 id="profile-title">Profile settings</h2><p id="profile-description">Manage your private market workspace.</p></div><button className="profile-close" type="button" onClick={onClose} aria-label="Close profile settings">×</button></header>
      <div className="profile-photo-row"><div className="profile-avatar" aria-label="Profile picture preview">{(session.display_name || 'M').trim().slice(0, 1).toUpperCase()}</div><div className="profile-photo-copy"><strong>{session.display_name || 'My account'}</strong><span>Personal account</span></div></div>
      <section className="profile-workspace-actions" aria-label="Private workspace actions"><div><h3>My market workspace</h3><p>Save a private snapshot or open reports saved to your account.</p></div><div className="profile-workspace-buttons"><button className="profile-secondary-button" type="button" onClick={onSaveReport} disabled={reportsBusy}>{reportsBusy ? 'Saving snapshot…' : 'Save market snapshot'}</button><button className="profile-secondary-button" type="button" onClick={onOpenReports}>My saved reports</button></div></section>
      <footer className="profile-dialog-footer"><span>Your watchlist, preferences, and saved reports belong to your account.</span><button className="profile-signout-button" type="button" onClick={onSignOut}>Sign out</button></footer>
    </section>
  </div>
}
