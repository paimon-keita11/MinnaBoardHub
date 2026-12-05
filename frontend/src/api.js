import axios from 'axios'
import { reactive } from 'vue'

const api = axios.create({
  baseURL: process.env.VUE_APP_API_URL || '',
  withCredentials: true
})

export const authState = reactive({ username: null })
let csrfToken
let sessionRequest

function updateSession(data) {
  authState.username = data.username
  csrfToken = data.csrf_token
}

export function loadSession() {
  if (!sessionRequest) {
    sessionRequest = api.get('/api/auth/session')
      .then(response => updateSession(response.data))
      .finally(() => { sessionRequest = null })
  }
  return sessionRequest
}

export async function post(path, data = {}) {
  if (!csrfToken) await loadSession()
  try {
    return await api.post(path, data, { headers: { 'X-CSRF-Token': csrfToken } })
  } catch (error) {
    if ([401, 403].includes(error.response?.status)) {
      await loadSession().catch(() => {})
    }
    throw error
  }
}

export async function changeSession(action, credentials) {
  const { data } = await post('/api/auth/' + action, credentials)
  updateSession(data)
}

export default api
