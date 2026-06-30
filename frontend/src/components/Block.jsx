import React from 'react'

// inline-markdown to HTML — same set of constructs the backend renderer handles,
// kept here so AI-mode blocks render without a server round-trip.
function escape(s) {
  return String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]))
}

function inline(text) {
  let s = escape(text)
  s = s.replace(/\[([^\]]+)\]\(\s*doc:([A-Za-z0-9_\-./]+)\s*\)/g,
    (_, a, slug) => `<a class="doc-link" href="/raw/${slug}">${a}</a>`)
  s = s.replace(/\[([^\]]+)\]\(\s*file:(\d+)\s*\)/g,
    (_, a, id) => `<a class="file-link" href="/api/raw/files/${id}">${a}</a>`)
  s = s.replace(/`([^`]+)`/g, '<code>$1</code>')
  s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
  s = s.replace(/(?<!\*)\*([^*\n]+)\*(?!\*)/g, '<em>$1</em>')
  return s
}

function renderMarkdown(md) {
  const lines = (md || '').split('\n')
  const out = []
  let i = 0
  while (i < lines.length) {
    const line = lines[i].trim()
    if (!line) { i++; continue }
    const h = line.match(/^(#{1,6})\s+(.*)$/)
    if (h) { out.push(`<h${h[1].length}>${inline(h[2])}</h${h[1].length}>`); i++; continue }
    if (/^[-*+]\s+/.test(line)) {
      const items = []
      while (i < lines.length && /^[-*+]\s+/.test(lines[i].trim())) {
        items.push(`<li>${inline(lines[i].trim().replace(/^[-*+]\s+/, ''))}</li>`)
        i++
      }
      out.push(`<ul>${items.join('')}</ul>`)
      continue
    }
    const para = []
    while (i < lines.length && lines[i].trim()) { para.push(lines[i]); i++ }
    out.push(`<p>${inline(para.join(' ').trim())}</p>`)
  }
  return out.join('\n')
}

function Plot({ data }) {
  // simple bar or line chart from {type: 'bar'|'line', x: [], y: [], title?}
  const w = 480, h = 220, pad = 32
  const xs = data.x || []
  const ys = data.y || []
  const n = Math.min(xs.length, ys.length)
  if (n === 0) return <div className="plot empty">[empty plot]</div>
  const ymin = Math.min(0, ...ys)
  const ymax = Math.max(...ys)
  const yrange = ymax - ymin || 1
  const xstep = (w - 2 * pad) / Math.max(n - 1, 1)
  function px(i) { return pad + i * xstep }
  function py(v) { return h - pad - ((v - ymin) / yrange) * (h - 2 * pad) }

  return (
    <figure className="plot">
      {data.title && <figcaption>{data.title}</figcaption>}
      <svg viewBox={`0 0 ${w} ${h}`} width="100%">
        <line x1={pad} y1={h - pad} x2={w - pad} y2={h - pad} stroke="#888" />
        <line x1={pad} y1={pad} x2={pad} y2={h - pad} stroke="#888" />
        {data.type === 'bar' && ys.map((v, i) => {
          const barW = Math.max(2, xstep * 0.7)
          const y0 = py(0)
          const y1 = py(v)
          return <rect key={i} x={px(i) - barW / 2} y={Math.min(y0, y1)} width={barW} height={Math.abs(y1 - y0)} fill="#5b8def" />
        })}
        {data.type !== 'bar' && (
          <polyline
            fill="none"
            stroke="#5b8def"
            strokeWidth="2"
            points={ys.slice(0, n).map((v, i) => `${px(i)},${py(v)}`).join(' ')}
          />
        )}
        {xs.slice(0, n).map((label, i) => (
          <text key={i} x={px(i)} y={h - pad + 14} fontSize="10" textAnchor="middle">{String(label)}</text>
        ))}
      </svg>
    </figure>
  )
}

function Table({ data }) {
  const headers = data.headers || (data.rows?.[0] ? Object.keys(data.rows[0]) : [])
  const rows = data.rows || []
  return (
    <table className="data-table">
      <thead><tr>{headers.map((h, i) => <th key={i}>{h}</th>)}</tr></thead>
      <tbody>
        {rows.map((r, i) => (
          <tr key={i}>
            {headers.map((h, j) => <td key={j}>{String(r[h] ?? '')}</td>)}
          </tr>
        ))}
      </tbody>
    </table>
  )
}

export default function Block({ type, data }) {
  if (type === 'markdown') {
    return <div className="md" dangerouslySetInnerHTML={{ __html: renderMarkdown(data.text || '') }} />
  }
  if (type === 'plot') return <Plot data={data} />
  if (type === 'table') return <Table data={data} />
  if (type === 'doc_link') {
    if (data.file_id) {
      return <p>📎 <a className="file-link" href={`/api/raw/files/${data.file_id}`}>{data.label || 'file'}</a></p>
    }
    return <p>→ <a className="doc-link" href={`/raw/${data.slug}`}>{data.label || data.slug}</a></p>
  }
  return <pre>{JSON.stringify(data, null, 2)}</pre>
}
