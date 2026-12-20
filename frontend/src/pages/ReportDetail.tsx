import { useEffect, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, DECISION_LABEL, formatDate, type Decision, type ReportDetail as Detail } from '../api'
import MatchCard from '../components/MatchCard'
import { Empty, ErrorNote, PageHeader } from '../components/ui'

const FILTERS: (Decision | 'all')[] = ['all', 'legal_action_candidate', 'manual_review']

export default function ReportDetail() {
  const { id = '' } = useParams()
  const [report, setReport] = useState<Detail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [filter, setFilter] = useState<Decision | 'all'>('all')

  useEffect(() => {
    api.report(id).then(setReport).catch((e) => setError(e.message))
  }, [id])

  const counts = useMemo(() => {
    const c: Record<string, number> = { all: report?.results.length ?? 0 }
    report?.results.forEach((r) => (c[r.decision] = (c[r.decision] ?? 0) + 1))
    return c
  }, [report])

  const shown = report?.results.filter((r) => filter === 'all' || r.decision === filter) ?? []

  return (
    <>
      <p className="crumb">
        <Link to="/reports">← Reports</Link>
      </p>
      <PageHeader title="Scan report">{report && formatDate(report.created)}</PageHeader>
      <ErrorNote error={error} />

      {report && (
        <>
          <div className="segmented wide">
            {FILTERS.map((f) => (
              <button key={f} className={filter === f ? 'on' : ''} onClick={() => setFilter(f)}>
                {f === 'all' ? 'All' : DECISION_LABEL[f]} <span className="count">{counts[f] ?? 0}</span>
              </button>
            ))}
          </div>
          {shown.length === 0 ? (
            <Empty>Nothing in this category.</Empty>
          ) : (
            shown.map((m) => <MatchCard key={`${m.suspect.suspect_id}-${m.design_id}`} m={m} />)
          )}
        </>
      )}
    </>
  )
}
