import React, { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'

// A dependency-free node-link view of the slice of the graph the viewer can see.
// Root sits at the center; docs ring around it; files sit on an outer ring. Clicking
// a doc navigates the raw browser; clicking a file opens it.
export default function GraphView() {
  const [g, setG] = useState(null)
  const [err, setErr] = useState('')
  const nav = useNavigate()

  useEffect(() => {
    let cancelled = false
    api.graph()
      .then((d) => { if (!cancelled) setG(d) })
      .catch((e) => { if (!cancelled) setErr(String(e.message || e)) })
    return () => { cancelled = true }
  }, [])

  const layout = useMemo(() => {
    if (!g) return null
    const W = 760, H = 560, cx = W / 2, cy = H / 2
    const nodes = g.nodes || []
    const edges = g.edges || []
    const root = nodes.find((n) => n.is_root)
    const docs = nodes.filter((n) => !n.is_root && n.type === 'doc')
    const files = nodes.filter((n) => n.type === 'file')
    const pos = {}
    if (root) pos[root.key] = { x: cx, y: cy }
    const rDoc = Math.min(W, H) / 2 - 90
    docs.forEach((n, i) => {
      const a = (2 * Math.PI * i) / Math.max(docs.length, 1) - Math.PI / 2
      pos[n.key] = { x: cx + rDoc * Math.cos(a), y: cy + rDoc * Math.sin(a) }
    })
    const rFile = Math.min(W, H) / 2 - 30
    files.forEach((n, i) => {
      const a = (2 * Math.PI * i) / Math.max(files.length, 1) - Math.PI / 2 + 0.3
      pos[n.key] = { x: cx + rFile * Math.cos(a), y: cy + rFile * Math.sin(a) }
    })
    return { W, H, nodes, edges, pos }
  }, [g])

  if (err) return <div className="err">{err}</div>
  if (!layout) return <div className="hint">loading graph…</div>
  if (!layout.nodes.length) return <div className="hint">No docs you can see yet.</div>

  const { W, H, nodes, edges, pos } = layout

  function openNode(n) {
    if (n.type === 'doc') nav(`/raw/${n.slug}`)
    else window.open(`/api/raw/files/${n.id}`, '_blank')
  }

  return (
    <div className="graph-view">
      <p className="meta">{nodes.length} nodes · {edges.length} links — only what you can access</p>
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label="knowledge graph">
        {edges.map((e, i) => {
          const a = pos[e.source], b = pos[e.target]
          if (!a || !b) return null
          return <line key={i} x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke="#3a4256" strokeWidth="1" />
        })}
        {nodes.map((n, i) => {
          const p = pos[n.key]
          if (!p) return null
          const fill = n.is_root ? '#e0b65b' : n.type === 'file' ? '#8a8f99' : n.is_index ? '#5bd6a0' : '#5b8def'
          const r = n.is_root ? 13 : n.is_index ? 9 : 7
          return (
            <g key={i} className="gnode" onClick={() => openNode(n)} style={{ cursor: 'pointer' }}>
              <circle cx={p.x} cy={p.y} r={r} fill={fill} />
              <text x={p.x} y={p.y - r - 4} fontSize="11" textAnchor="middle" fill="#cdd3df">{n.title}</text>
            </g>
          )
        })}
      </svg>
    </div>
  )
}
