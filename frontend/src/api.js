const KEY = 'maya_session'

async function request(path, { method = 'GET', body, sessionId } = {}) {
  const headers = {}
  if (body) headers['Content-Type'] = 'application/json'
  if (sessionId) headers['X-Session-ID'] = sessionId
  const response = await fetch(path, { method, headers, body: body && JSON.stringify(body) })
    .catch(() => { throw new Error('We can’t reach the server. Check your connection and try again.') })
  const data = response.status === 204 ? null : await response.json().catch(() => null)
  if (!response.ok) {
    const error = new Error(typeof data?.detail === 'string' ? data.detail : 'Please check your details and try again.')
    error.status = response.status
    throw error
  }
  return data
}

let creating = null
function session(renew) {
  if (renew) localStorage.removeItem(KEY)
  const saved = localStorage.getItem(KEY)
  if (saved) return saved
  // Shared promise so two components never create two sessions.
  creating ??= request('/api/session', { method: 'POST' })
    .then((data) => {
      localStorage.setItem(KEY, data.session_id)
      return data.session_id
    })
    .finally(() => { creating = null })
  return creating
}

/** Every call carries this browser's session; an expired one is replaced once. */
export async function api(path, options = {}) {
  const sessionId = await session()
  try {
    return await request(path, { ...options, sessionId })
  } catch (error) {
    if (error.status !== 401) throw error
    return request(path, { ...options, sessionId: await session(true) })
  }
}
