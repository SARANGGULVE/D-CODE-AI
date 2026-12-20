import { useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { api, type Job } from '../api'
import { JOB_PAGE, useJobs, type JobKind } from '../jobs'

/** Small status cards (bottom-right, every page) for tracked jobs whose own page is not open. */
export default function JobTray() {
  const { jobs, dismiss } = useJobs()
  const { pathname } = useLocation()
  const [state, setState] = useState<Partial<Record<JobKind, Job>>>({})
  const tracked = Object.entries(jobs) as [JobKind, string][]
  const key = tracked.map(([k, id]) => `${k}:${id}`).join(',')

  useEffect(() => {
    if (!key) return
    let cancelled = false
    let timer: number | undefined
    const tick = async () => {
      const entries = key.split(',').map((s) => s.split(':') as [JobKind, string])
      const results = await Promise.all(entries.map(([, id]) => api.job(id).catch(() => null)))
      if (cancelled) return
      setState(Object.fromEntries(entries.map(([k], i) => [k, results[i]]).filter(([, j]) => j)))
      if (results.some((j) => j && (j.status === 'queued' || j.status === 'running'))) timer = window.setTimeout(tick, 3000)
    }
    tick()
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [key])

  const cards = tracked.filter(([kind]) => pathname !== JOB_PAGE[kind].path && state[kind])
  if (!cards.length) return null

  return (
    <div className="job-tray">
      {cards.map(([kind]) => {
        const job = state[kind]!
        const active = job.status === 'queued' || job.status === 'running'
        const last = job.log[job.log.length - 1]
        const needsAction = active && !!last?.includes('ACTION NEEDED')
        return (
          <div key={kind} className={`tray-card ${needsAction ? 'tray-action' : ''}`}>
            {needsAction && <div className="tray-alert">Action needed: complete Google's check in the Edge window</div>}
            <div className="tray-head">
              {active && <span className="spinner" aria-label="running" />}
              <b>{JOB_PAGE[kind].label}</b>
              <span className={`status status-${job.status}`}>{job.status}</span>
              {!active && (
                <button className="tray-close" onClick={() => dismiss(kind)} aria-label="Dismiss">
                  ×
                </button>
              )}
            </div>
            <div className="tray-line">
              {job.status === 'done' && job.kind === 'sync'
                ? last
                : job.status === 'done'
                ? `${job.summary.checked ?? 0} checked · ${job.summary.legal_action_candidate ?? 0} legal action · ${job.summary.manual_review ?? 0} review`
                : job.status === 'failed'
                  ? job.error
                  : last ?? 'Starting…'}
            </div>
            <div className="tray-actions">
              <Link to={JOB_PAGE[kind].path}>{active ? 'View progress →' : 'View details →'}</Link>
              {job.report_id && <Link to={`/reports/${job.report_id}`}>Open report →</Link>}
            </div>
          </div>
        )
      })}
    </div>
  )
}
