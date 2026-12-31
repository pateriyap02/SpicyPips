async function requestProfile(client, path, options = {}) {
  const { data, error } = await client.auth.getSession()
  if (error || !data.session?.access_token) throw new Error('Your Google session expired. Sign in again to manage your profile.')
  let response
  try {
    response = await fetch(path, {
      ...options,
      cache: 'no-store',
      credentials: 'omit',
      headers: { ...options.headers, Authorization: `Bearer ${data.session.access_token}` },
    })
  } catch {
    throw new Error('Spicy Pips could not be reached. Check your connection and retry.')
  }
  let result
  try { result = await response.json() } catch { result = {} }
  if (!response.ok) {
    if (response.status === 401) throw new Error('Your Google session expired. Sign in again to manage your profile.')
    throw new Error(typeof result.detail === 'string' ? result.detail : 'Your profile could not be updated. Please retry.')
  }
  return result
}

export const readUserProfile = (client) => requestProfile(client, '/api/user/profile')

export const updateUserProfile = (client, displayName) => requestProfile(client, '/api/user/profile', {
  method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ display_name: displayName }),
})

export const uploadUserAvatar = (client, file) => requestProfile(client, '/api/user/profile/avatar', {
  method: 'PUT', headers: { 'Content-Type': file.type }, body: file,
})

export const removeUserAvatar = (client) => requestProfile(client, '/api/user/profile/avatar', { method: 'DELETE' })
