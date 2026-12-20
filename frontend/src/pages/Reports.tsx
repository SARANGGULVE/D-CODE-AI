import { useEffect, useState } from 'react'
import { api, type ReportSummary } from '../api'
import { Empty, ErrorNote, PageHeader } from '../components/ui'
import { ReportTable } from './Dashboard'

export default function Reports() {
  const [reports, setReports] = useState<ReportSummary[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api.reports().then(setReports).catch((e) => setError(e.message))
  }, [])

  return (
    <>
      <PageHeader title="Reports">Every scan and hunt run, newest first.</PageHeader>
      {!!reports?.length && (
        <div className="toolbar">
          <a className="btn btn-primary" href="/api/export/reports.xlsx" download>
            Export to Excel
          </a>
          <span className="muted small">All reports in one file: Design_no, Suspect_Name, Image_URL, Listing_Page, Match %</span>
        </div>
      )}
      <ErrorNote error={error} />
      {reports && (reports.length ? <ReportTable reports={reports} /> : <Empty>No reports yet.</Empty>)}
    </>
  )
}
