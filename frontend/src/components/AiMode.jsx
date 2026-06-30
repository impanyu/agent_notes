import React, { useRef, useState } from 'react'
import { api } from '../api'
import { useAuth } from '../App.jsx'
import Block from './Block.jsx'

export default function AiMode() {
  const { me } = useAuth()
  const [query, setQuery] = useState('')
  const [busy, setBusy] = useState(false)
  const [page, setPage] = useState(null)
  const [err, setErr] = useState('')
  const fileRef = useRef(null)

  async function submit(e) {
    e?.preventDefault?.()
    if (!query.trim()) return
    setBusy(true); setErr(''); setPage(null)
    try {
      const r = await api.aiQuery(query)
      setPage(r)
    } catch (e) {
      setErr(String(e.message || e))
    } finally {
      setBusy(false)
    }
  }

  async function uploadChosen(e) {
    const f = e.target.files?.[0]
    if (!f) return
    setBusy(true); setErr(''); setPage(null)
    try {
      const r = await api.aiUpload(f)
      setPage(r)
    } catch (e) {
      setErr(String(e.message || e))
    } finally {
      setBusy(false)
      e.target.value = ''
    }
  }

  return (
    <div className="ai">
      <form className="urlbar" onSubmit={submit}>
        <input
          autoFocus
          placeholder="Ask anything, or paste notes for the agent to save…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          disabled={busy}
        />
        <button type="submit" disabled={busy}>{busy ? '…' : 'Go'}</button>
        {me && !me.is_public && (
          <>
            <button type="button" onClick={() => fileRef.current?.click()} disabled={busy}>📎 upload</button>
            <input
              ref={fileRef}
              type="file"
              style={{ display: 'none' }}
              onChange={uploadChosen}
            />
          </>
        )}
      </form>

      {err && <div className="err">{err}</div>}
      {!page && !busy && (
        <div className="hint">
          <p>Try:</p>
          <ul>
            <li><i>"What do I know about prompt caching?"</i></li>
            <li><i>"Take notes: We decided to use SQLite for metadata."</i></li>
            <li><i>"Find all docs about permissions."</i></li>
          </ul>
        </div>
      )}

      {page && (
        <div className="page-blocks">
          {page.blocks.map((b, i) => (
            <Block key={i} type={b.type} data={b.data} />
          ))}
          {page.consulted_docs?.length ? (
            <div className="consulted">
              <h4>Consulted docs</h4>
              <ul>
                {page.consulted_docs.map((s, i) => (
                  <li key={i}><a href={`/raw/${s}`}>{s}</a></li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      )}
    </div>
  )
}
