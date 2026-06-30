const BASE = ''

function getToken() {
  return localStorage.getItem('token') || ''
}

function authHeaders() {
  const t = getToken()
  return t ? { Authorization: `Bearer ${t}` } : {}
}

async function request(path, opts = {}) {
  const headers = { 'Content-Type': 'application/json', ...authHeaders(), ...(opts.headers || {}) }
  const res = await fetch(BASE + path, { ...opts, headers })
  if (!res.ok) {
    const detail = await res.text().catch(() => '')
    throw new Error(`${res.status} ${res.statusText}: ${detail.slice(0, 200)}`)
  }
  const ct = res.headers.get('content-type') || ''
  return ct.includes('application/json') ? res.json() : res.text()
}

export const api = {
  setToken(t) {
    if (t) localStorage.setItem('token', t)
    else localStorage.removeItem('token')
  },
  hasToken: () => Boolean(getToken()),

  me: () => request('/api/auth/me'),
  register: (email, password) =>
    request('/api/auth/register', { method: 'POST', body: JSON.stringify({ email, password }) }),
  login: (email, password) =>
    request('/api/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) }),

  root: () => request('/api/raw/root'),
  listDocs: (q = '') => request('/api/raw/docs' + (q ? `?q=${encodeURIComponent(q)}` : '')),
  getDoc: (slug) => request('/api/raw/docs/' + encodeURIComponent(slug)),
  graph: () => request('/api/raw/graph'),

  aiQuery: (query) =>
    request('/api/ai/query', { method: 'POST', body: JSON.stringify({ query }) }),
  aiUpload: async (file) => {
    const fd = new FormData()
    fd.append('file', file)
    const res = await fetch('/api/ai/upload', { method: 'POST', headers: authHeaders(), body: fd })
    if (!res.ok) throw new Error(await res.text())
    return res.json()
  },

  createDoc: (body) =>
    request('/api/docs', { method: 'POST', body: JSON.stringify(body) }),
  updateDoc: (id, body) =>
    request('/api/docs/' + id, { method: 'PATCH', body: JSON.stringify(body) }),
  setPermission: (body) =>
    request('/api/permissions', { method: 'POST', body: JSON.stringify(body) }),
}
