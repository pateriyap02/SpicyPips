// Hosting outages can return an HTML error page instead of an API response.
export async function readApiJson(response) {
  try {
    return await response.json()
  } catch (error) {
    if (error.name === 'AbortError') throw error
    throw new Error('Spicy Pips is temporarily unavailable. Please retry in a moment.')
  }
}
