import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, formatDate, type ReportSummary, type Stats } from '../api'
import { Empty, ErrorNote, PageHeader } from '../components/ui'

export default function Dashboard() {
  const [stats, setStats] = useState<Stats | null>(null)
  const [reports, setReports] = useState<ReportSummary[]>([])
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    Promise.all([api.stats(), api.reports()])
      .then(([s, r]) => {
        setStats(s)
        setReports(r)
      })
      .catch((e) => setError(`Cannot reach the API (${e.message}). Is \`uv run d-code-ai serve\` running?`))
  }, [])

  const pct = stats && stats.designs_total ? Math.round((stats.designs_indexed / stats.designs_total) * 100) : 0
  const flagged = reports.reduce((n, r) => n + r.legal_action_candidate, 0)
  const review = reports.reduce((n, r) => n + r.manual_review, 0)

  return (
    <>
      <PageHeader title="Dashboard">{stats?.company}</PageHeader>
      <ErrorNote error={error} />
      {stats && !stats.api_key_set && (
        <div className="alert alert-warn">GOOGLE_API_KEY is not set in .env. Scans and hunts will fail until it is.</div>
      )}

      {stats && (
        <div className="tiles">
          <div className="tile">
            <div className="tile-label">Catalog indexed</div>
            <div className="tile-value">
              {stats.designs_indexed.toLocaleString()}
              <span className="tile-of"> / {stats.designs_total.toLocaleString()}</span>
            </div>
            <div className="progress">
              <div style={{ width: `${pct}%` }} />
            </div>
            <div className="tile-foot">{pct}% · only indexed designs can be matched</div>
          </div>
          <div className="tile">
            <div className="tile-label">Legal-action candidates</div>
            <div className="tile-value t-legal">{flagged}</div>
            <div className="tile-foot">≥ {stats.legal_threshold}% similarity, all reports</div>
          </div>
          <div className="tile">
            <div className="tile-label">Manual review</div>
            <div className="tile-value t-review">{review}</div>
            <div className="tile-foot">
              {stats.review_threshold}–{stats.legal_threshold}% similarity
            </div>
          </div>
          <div className="tile">
            <div className="tile-label">Models</div>
            <div className="tile-models">
              <span>Analyst</span> <code>{stats.models.analyst}</code>
              <span>Judge</span> <code>{stats.models.judge}</code>
              <span>Legal</span> <code>{stats.models.text}</code>
            </div>
          </div>
        </div>
      )}

      <div className="actions-row">
        <Link className="btn btn-primary" to="/scan">
          Scan suspect images
        </Link>
        <Link className="btn" to="/hunt">
          Hunt the web for copies
        </Link>
      </div>

      <h2>Recent reports</h2>
      {reports.length === 0 ? (
        <Empty>No reports yet. Run a scan or a hunt.</Empty>
      ) : (
        <ReportTable reports={reports.slice(0, 8)} />
      )}
    </>
  )
}

export function ReportTable({ reports }: { reports: ReportSummary[] }) {
  return (
    <table className="table">
      <thead>
        <tr>
          <th>Run</th>
          <th className="num">Checked</th>
          <th className="num">Legal action</th>
          <th className="num">Review</th>
          <th className="num">Top score</th>
          <th />
        </tr>
      </thead>
      <tbody>
        {reports.map((r) => (
          <tr key={r.id}>
            <td>{formatDate(r.created)}</td>
            <td className="num">{r.checked}</td>
            <td className={`num ${r.legal_action_candidate ? 't-legal strong' : ''}`}>{r.legal_action_candidate}</td>
            <td className={`num ${r.manual_review ? 't-review' : ''}`}>{r.manual_review}</td>
            <td className="num">{r.top_score == null ? '—' : `${r.top_score}%`}</td>
            <td className="num">
              <Link to={`/reports/${r.id}`}>Open →</Link>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}
