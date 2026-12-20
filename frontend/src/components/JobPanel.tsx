import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type Job } from '../api'

/** Follows a background scan/hunt job: polls its status and shows the live log. */
export default function JobPanel({ jobId }: { jobId: string }) {
  const [job, setJob] = useState<Job | null>(null)
  const [error, setError] = useState<string | null>(null)
  const logRef = useRef<HTMLPreElement>(null)

  useEffect(() => {
    let cancelled = false
    let timer: number | undefined
    const tick = async () => {
      try {
        const j = await api.job(jobId)
        if (cancelled) return
        setJob(j)
        setError(null)
        if (j.status === 'queued' || j.status === 'running') timer = window.setTimeout(tick, 2000)
      } catch (e) {
        if (cancelled) return
        setError((e as Error).message)
        timer = window.setTimeout(tick, 4000)
      }
    }
    tick()
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [jobId])

  useEffect(() => {
    logRef.current?.scrollTo({ top: logRef.current.scrollHeight })
  }, [job?.log.length])

  if (!job) return <div className="card">{error ?? 'Starting…'}</div>

  const active = job.status === 'queued' || job.status === 'running'
  return (
    <div className="card job">
      <div className="job-head">
        <div>
          <span className={`status status-${job.status}`}>{job.status}</span>
          <span className="muted"> {job.kind} job · {job.id}</span>
        </div>
        {active && <span className="spinner" aria-label="running" />}
      </div>

      {active && job.log[job.log.length - 1]?.includes('ACTION NEEDED') && (
        <div className="alert alert-warn">
          <b>Action needed:</b> Google is asking for a check in the Edge window that opened for Google Lens. Switch
          to that window and complete it - the hunt waits up to 3 minutes.
        </div>
      )}

      {job.log.length > 0 && (
        <pre className="log" ref={logRef}>
          {job.log.join('\n')}
        </pre>
      )}

      {job.status === 'failed' && <div className="alert alert-error">{job.error}</div>}

      {job.status === 'done' && job.kind !== 'sync' && (
        <div className="job-done">
          <div className="job-counts">
            <span>
              <b>{job.summary.checked ?? 0}</b> checked
            </span>
            <span className="t-legal">
              <b>{job.summary.legal_action_candidate ?? 0}</b> legal action
            </span>
            <span className="t-review">
              <b>{job.summary.manual_review ?? 0}</b> manual review
            </span>
            <span className="t-nomatch">
              <b>{job.summary.no_match ?? 0}</b> no match
            </span>
          </div>
          {job.report_id ? (
            <Link className="btn btn-primary" to={`/reports/${job.report_id}`}>
              Open report →
            </Link>
          ) : (
            <span className="muted small">No match high enough to save - no report saved.</span>
          )}
        </div>
      )}
    </div>
  )
}
