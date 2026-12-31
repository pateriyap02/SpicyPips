import { afterEach, describe, expect, it, vi } from 'vitest'
import { readUserProfile, removeUserAvatar, updateUserProfile, uploadUserAvatar } from './userProfileApi.js'

const clientFor = (session = { access_token: 'verified-google-token' }) => ({
  auth: { getSession: vi.fn().mockResolvedValue({ data: { session } }) },
})
const response = (data, ok = true, status = 200) => Promise.resolve({ ok, status, json: async () => data })

afterEach(() => vi.unstubAllGlobals())

describe('authenticated Google profile requests', () => {
  it('sends the verified Supabase access token without browser cookies', async () => {
    const fetch = vi.fn(() => response({ display_name: 'Mira' }))
    vi.stubGlobal('fetch', fetch)
    await expect(readUserProfile(clientFor())).resolves.toEqual({ display_name: 'Mira' })
    expect(fetch).toHaveBeenCalledWith('/api/user/profile', expect.objectContaining({
      cache: 'no-store', credentials: 'omit', headers: { Authorization: 'Bearer verified-google-token' },
    }))
  })

  it('does not request a profile without a current Google session', async () => {
    const fetch = vi.fn()
    vi.stubGlobal('fetch', fetch)
    await expect(readUserProfile(clientFor(null))).rejects.toThrow('Your Google session expired')
    expect(fetch).not.toHaveBeenCalled()
  })

  it('surfaces expired auth and uses profile-only update and avatar routes', async () => {
    const fetch = vi.fn()
      .mockImplementationOnce(() => response({ detail: 'Expired' }, false, 401))
      .mockImplementationOnce(() => response({ display_name: 'Mira' }))
      .mockImplementationOnce(() => response({ avatar_data: 'data:image/webp;base64,AA==' }))
      .mockImplementationOnce(() => response({ avatar_data: null }))
    vi.stubGlobal('fetch', fetch)
    const client = clientFor()
    await expect(readUserProfile(client)).rejects.toThrow('Your Google session expired')
    await updateUserProfile(client, 'Mira')
    const photo = new File(['image'], 'profile.png', { type: 'image/png' })
    await uploadUserAvatar(client, photo)
    await removeUserAvatar(client)
    expect(fetch.mock.calls.map(([path, options = {}]) => [path, options.method, options.headers?.['Content-Type'] || 'application/json'])).toEqual([
      ['/api/user/profile', undefined, 'application/json'],
      ['/api/user/profile', 'PATCH', 'application/json'],
      ['/api/user/profile/avatar', 'PUT', 'image/png'],
      ['/api/user/profile/avatar', 'DELETE', 'application/json'],
    ])
  })
})
