import React, { createContext, useContext, useEffect, useState } from 'react'
import { Link, Navigate, Route, Routes, useNavigate, useLocation } from 'react-router-dom'
import { api } from './api'
import Landing from './components/Landing.jsx'
import RawMode from './components/RawMode.jsx'
import AiMode from './components/AiMode.jsx'

const AuthContext = createContext(null)
export const useAuth = () => useContext(AuthContext)

function AuthProvider({ children }) {
  const [me, setMe] = useState(null)
  const [loading, setLoading] = useState(true)

  async function refresh() {
    try {
      const m = await api.me()
      setMe(m)
    } catch {
      setMe(null)
    } finally {
      setLoading(false)
    }
  }
  useEffect(() => { refresh() }, [])

  async function login(email, password) {
    const r = await api.login(email, password)
    api.setToken(r.token)
    await refresh()
  }
  async function register(email, password) {
    const r = await api.register(email, password)
    api.setToken(r.token)
    await refresh()
  }
  function logout() {
    api.setToken(null)
    setMe(null)
  }
  return (
    <AuthContext.Provider value={{ me, loading, login, register, logout, refresh }}>
      {children}
    </AuthContext.Provider>
  )
}

function TopBar() {
  const { me, logout } = useAuth()
  const loc = useLocation()
  return (
    <header className="topbar">
      <Link className="brand" to="/">agent_notes</Link>
      <nav>
        <Link className={loc.pathname.startsWith('/raw') ? 'active' : ''} to="/raw">Raw</Link>
        <Link className={loc.pathname.startsWith('/ai') ? 'active' : ''} to="/ai">AI</Link>
      </nav>
      <div className="spacer" />
      <div className="who">
        {me && !me.is_public ? (
          <>
            <span>{me.email}</span>
            <button onClick={logout}>logout</button>
          </>
        ) : (
          <Link to="/">login</Link>
        )}
      </div>
    </header>
  )
}

export default function App() {
  return (
    <AuthProvider>
      <TopBar />
      <main className="page">
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route path="/raw" element={<RawMode />} />
          <Route path="/raw/:slug" element={<RawMode />} />
          <Route path="/ai" element={<AiMode />} />
          <Route path="*" element={<Navigate to="/" />} />
        </Routes>
      </main>
    </AuthProvider>
  )
}
