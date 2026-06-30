import React, { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../App.jsx'

export default function Landing() {
  const { me, login, register, logout } = useAuth()
  const nav = useNavigate()
  const [mode, setMode] = useState('login') // login | register
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [err, setErr] = useState('')

  async function submit(e) {
    e.preventDefault()
    setErr('')
    try {
      if (mode === 'login') await login(email, password)
      else await register(email, password)
      setEmail(''); setPassword('')
    } catch (e) {
      setErr(String(e.message || e))
    }
  }

  return (
    <div className="landing">
      <h1 className="hero">A permissioned, agent-maintained knowledge graph.</h1>
      <p className="lede">
        Pick a mode below. Raw mode lets you browse the notes directly, like a wiki.
        AI mode lets you talk to a personal agent that searches, summarizes, and writes notes for you.
      </p>

      <div className="mode-cards">
        <div className="card" onClick={() => nav('/raw')}>
          <h2>Raw</h2>
          <p>Browse the document graph. Hyperlinks, backlinks, and the root index.</p>
          <button>Browse →</button>
        </div>
        <div className="card" onClick={() => nav('/ai')}>
          <h2>AI</h2>
          <p>One input box. Ask, upload, get a composed page back.</p>
          <button>Open AI mode →</button>
        </div>
      </div>

      <section className="auth-box">
        {me && !me.is_public ? (
          <div>
            <p>Signed in as <b>{me.email}</b>{me.is_admin ? ' (admin)' : ''}.</p>
            <button onClick={logout}>Sign out</button>
          </div>
        ) : (
          <form onSubmit={submit}>
            <h3>{mode === 'login' ? 'Sign in' : 'Create account'}</h3>
            <input
              type="email"
              placeholder="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
            <input
              type="password"
              placeholder="password (min 6)"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              minLength={6}
            />
            <button type="submit">{mode === 'login' ? 'Sign in' : 'Register'}</button>
            <a
              className="switch"
              onClick={() => setMode(mode === 'login' ? 'register' : 'login')}
            >
              {mode === 'login' ? 'or create an account' : 'or sign in'}
            </a>
            {err && <div className="err">{err}</div>}
            <p className="muted">
              Or skip and browse as <b>public</b> — only publicly-readable docs will appear.
            </p>
          </form>
        )}
      </section>
    </div>
  )
}
