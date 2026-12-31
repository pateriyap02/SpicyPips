import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import UserProfileDialog from './UserProfileDialog.jsx'
import { removeUserAvatar, updateUserProfile, uploadUserAvatar } from './userProfileApi.js'

vi.mock('./userProfileApi.js', () => ({
  readUserProfile: vi.fn(), removeUserAvatar: vi.fn(), updateUserProfile: vi.fn(), uploadUserAvatar: vi.fn(),
}))

const profile = {
  display_name: 'Mira Rao', email: 'mira@example.com', provider: 'Google',
  google_avatar_url: 'https://lh3.googleusercontent.com/avatar', avatar_data: null,
}
const client = { auth: { getSession: vi.fn() } }

beforeEach(() => {
  vi.clearAllMocks()
  if (!URL.createObjectURL) URL.createObjectURL = vi.fn(() => 'blob:profile-preview')
  else vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:profile-preview')
  if (!URL.revokeObjectURL) URL.revokeObjectURL = vi.fn()
  else vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
})

function renderDialog(props = {}) {
  const { theme = 'dark', ...dialogProps } = props
  const onProfileChange = vi.fn()
  const onSignOut = props.onSignOut || vi.fn()
  const onClose = props.onClose || vi.fn()
  const onReload = props.onReload || vi.fn()
  render(<div className="terminal-shell" data-theme={theme}><UserProfileDialog client={client} profile={profile} loading={false} error="" onReload={onReload} onProfileChange={onProfileChange} onSignOut={onSignOut} onClose={onClose} {...dialogProps} /></div>)
  return { onProfileChange, onSignOut, onClose, onReload }
}

describe('Google account profile', () => {
  it('shows verified identity as read-only and saves the editable display name', async () => {
    const updated = { ...profile, display_name: 'Mira' }
    updateUserProfile.mockResolvedValue(updated)
    const { onProfileChange } = renderDialog()
    expect(screen.getByLabelText('Google account email')).toHaveValue('mira@example.com')
    expect(screen.getByLabelText('Google account email')).toBeDisabled()
    expect(screen.getByLabelText('Sign-in method')).toHaveValue('Google')
    expect(screen.getByLabelText('Sign-in method')).toBeDisabled()
    const name = screen.getByLabelText('Display name')
    await userEvent.clear(name)
    await userEvent.type(name, 'Mira')
    await userEvent.click(screen.getByRole('button', { name: 'Save name' }))
    expect(updateUserProfile).toHaveBeenCalledWith(client, 'Mira')
    expect(onProfileChange).toHaveBeenCalledWith(updated)
    expect(await screen.findByRole('status')).toHaveTextContent('Your profile name was saved.')
  })

  it('validates photo type and size before uploading', () => {
    renderDialog()
    const input = screen.getByLabelText('Choose a profile photo')
    fireEvent.change(input, { target: { files: [new File(['bad'], 'avatar.svg', { type: 'image/svg+xml' })] } })
    expect(screen.getByRole('alert')).toHaveTextContent('Choose a JPEG, PNG, or WebP image.')
    expect(uploadUserAvatar).not.toHaveBeenCalled()
    fireEvent.change(input, { target: { files: [new File([new Uint8Array(2 * 1024 * 1024 + 1)], 'large.png', { type: 'image/png' })] } })
    expect(screen.getByRole('alert')).toHaveTextContent('Choose an image no larger than 2 MB.')
  })

  it('uploads a selected photo and updates the sidebar profile', async () => {
    const updated = { ...profile, avatar_data: 'data:image/webp;base64,AA==' }
    uploadUserAvatar.mockResolvedValue(updated)
    const { onProfileChange } = renderDialog()
    const file = new File(['picture'], 'avatar.png', { type: 'image/png' })
    fireEvent.change(screen.getByLabelText('Choose a profile photo'), { target: { files: [file] } })
    expect(await screen.findByRole('button', { name: 'Save photo' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Save photo' }))
    expect(uploadUserAvatar).toHaveBeenCalledWith(client, file)
    expect(onProfileChange).toHaveBeenCalledWith(updated)
    expect(await screen.findByRole('status')).toHaveTextContent('Your profile photo was saved.')
  })

  it('removes a custom photo and falls back to the Google avatar', async () => {
    const existing = { ...profile, avatar_data: 'data:image/webp;base64,AA==' }
    removeUserAvatar.mockResolvedValue({ ...profile, avatar_data: null })
    renderDialog({ profile: existing })
    await userEvent.click(screen.getByRole('button', { name: 'Remove photo' }))
    expect(removeUserAvatar).toHaveBeenCalledWith(client)
    expect(screen.getByRole('img', { name: 'Profile' })).toHaveAttribute('src', profile.google_avatar_url)
  })

  it('shows a loading state while the profile is being fetched', () => {
    renderDialog({ loading: true })
    expect(screen.getByRole('status')).toHaveTextContent('Loading your profile')
  })

  it('supports light and dark themes and a compact mobile dialog layout', () => {
    renderDialog({ theme: 'light' })
    expect(screen.getByRole('dialog').closest('[data-theme="light"]')).toBeInTheDocument()
    const styles = readFileSync(resolve(process.cwd(), 'src/user-profile.css'), 'utf8')
    expect(styles).toContain('.terminal-shell[data-theme="dark"] .profile-dialog')
    expect(styles).toContain('@media(max-width:600px)')
    expect(styles).toContain('max-height:94svh')
    expect(styles).toContain('overflow-x:hidden')
    expect(styles).toContain('env(safe-area-inset-bottom)')
    expect(styles).toContain('min-height:44px')
    expect(styles).toContain('.sidebar-account-profile.profile-open-button')
  })

  it('shows session errors with retry and sign-out actions', async () => {
    const onReload = vi.fn(); const onSignOut = vi.fn()
    renderDialog({ error: 'Your Google session expired. Sign in again to manage your profile.', onReload, onSignOut })
    await userEvent.click(screen.getByRole('button', { name: 'Retry' }))
    await userEvent.click(screen.getByRole('button', { name: 'Sign out' }))
    expect(onReload).toHaveBeenCalledOnce()
    expect(onSignOut).toHaveBeenCalledOnce()
    expect(screen.getByRole('dialog').closest('[data-theme="dark"]')).toBeInTheDocument()
  })
})
