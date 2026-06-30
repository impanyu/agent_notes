import React, { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api } from '../api'
import GraphView from './GraphView.jsx'

export default function RawMode() {
  const { slug } = useParams()
  const nav = useNavigate()
  const [doc, setDoc] = useState(null)
  const [list, setList] = useState([])
  const [err, setErr] = useState('')
  const [q, setQ] = useState('')
  const [showGraph, setShowGraph] = useState(false)

  useEffect(() => {
    setErr('')
    let cancelled = false
    async function load() {
      try {
        if (slug) {
          const d = await api.getDoc(slug)
          if (!cancelled) setDoc(d)
        } else {
          const d = await api.root()
          if (!cancelled) setDoc(d)
        }
        const ls = await api.listDocs(q)
        if (!cancelled) setList(ls)
      } catch (e) {
        if (!cancelled) setErr(String(e.message || e))
      }
    }
    load()
    return () => { cancelled = true }
  }, [slug])

  async function search(e) {
    e.preventDefault()
    try {
      const ls = await api.listDocs(q)
      setList(ls)
    } catch (e) {
      setErr(String(e.message || e))
    }
  }

  // intercept internal /raw links so they navigate via router
  function onContentClick(e) {
    const a = e.target.closest('a.doc-link')
    if (a) {
      const href = a.getAttribute('href') || ''
      if (href.startsWith('/raw/')) {
        e.preventDefault()
        nav(href)
      }
    }
  }

  return (
    <div className="raw">
      <aside className="sidebar">
        <button className="graph-toggle" onClick={() => setShowGraph((v) => !v)}>
          {showGraph ? '📄 documents' : '🕸 graph view'}
        </button>
        <form onSubmit={search}>
          <input
            placeholder="search docs…"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
        </form>
        <ul className="doc-list">
          <li><Link to="/raw">⌂ root</Link></li>
          {list.map((d) => (
            <li key={d.id}>
              <Link to={`/raw/${d.slug}`}>{d.title}</Link>
              {d.is_index && <span className="tag">index</span>}
            </li>
          ))}
        </ul>
      </aside>

      <article className="doc">
        {err && <div className="err">{err}</div>}
        {showGraph && <GraphView />}
        {!showGraph && doc && (
          <>
            <header>
              <h1>{doc.title}</h1>
              <div className="meta">
                <code>{doc.slug}</code>
                <span> · updated {new Date(doc.updated_at).toLocaleString()}</span>
              </div>
            </header>
            <div
              className="rendered"
              dangerouslySetInnerHTML={{ __html: doc.rendered_html || '' }}
              onClick={onContentClick}
            />
            {(doc.outbound_links?.length || doc.backlinks?.length) ? (
              <footer className="links">
                {doc.outbound_links?.length ? (
                  <div>
                    <h4>Outbound</h4>
                    <ul>
                      {doc.outbound_links.map((l, i) => (
                        <li key={i}>{l.anchor_text} → <code>{l.target_type}:{l.target_id}</code></li>
                      ))}
                    </ul>
                  </div>
                ) : null}
                {doc.backlinks?.length ? (
                  <div>
                    <h4>Backlinks</h4>
                    <ul>
                      {doc.backlinks.map((l, i) => (
                        <li key={i}>← doc #{l.source_doc_id} ({l.anchor_text})</li>
                      ))}
                    </ul>
                  </div>
                ) : null}
              </footer>
            ) : null}
          </>
        )}
      </article>
    </div>
  )
}
