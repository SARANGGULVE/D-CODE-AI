import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { api } from './api'

/**
 * Background jobs are tracked app-wide (not inside a page), so switching pages never loses a running scan/hunt.
 * Tracked job ids are kept in localStorage (they survive a reload) and, on start-up, recovered from the server's
 * job list in case the browser forgot them.
 */
export type JobKind = 'scan' | 'hunt' | 'lens' | 'sync'
type Tracked = Partial<Record<JobKind, string>>

const KEY = 'activeJobs'
export const JOB_PAGE: Record<JobKind, { path: string; label: string }> = {
  scan: { path: '/scan', label: 'Scan' },
  hunt: { path: '/hunt', label: 'Hunt' },
  lens: { path: '/lens', label: 'Google Lens check' },
  sync: { path: '/catalog', label: 'Catalog sync' },
}

interface JobsContext {
  jobs: Tracked
  track: (kind: JobKind, id: string) => void
  dismiss: (kind: JobKind) => void
}

const Ctx = createContext<JobsContext | null>(null)

function load(): Tracked {
  try {
    return JSON.parse(localStorage.getItem(KEY) || '{}') as Tracked
  } catch {
    return {}
  }
}

export function JobsProvider({ children }: { children: ReactNode }) {
  const [jobs, setJobs] = useState<Tracked>(load)

  useEffect(() => localStorage.setItem(KEY, JSON.stringify(jobs)), [jobs])

  // Recover jobs still running on the server (e.g. started in another tab, or browser storage cleared).
  useEffect(() => {
    api
      .jobs()
      .then((list) => {
        const running = list.filter((j) => j.status === 'queued' || j.status === 'running')
        setJobs((cur) => {
          const next = { ...cur }
          for (const j of [...running].reverse()) next[j.kind] = j.id // newest wins
          // forget ids the server no longer knows (it was restarted)
          for (const k of Object.keys(next) as JobKind[]) if (!list.some((j) => j.id === next[k])) delete next[k]
          return next
        })
      })
      .catch(() => {})
  }, [])

  const track = useCallback((kind: JobKind, id: string) => setJobs((cur) => ({ ...cur, [kind]: id })), [])
  const dismiss = useCallback(
    (kind: JobKind) =>
      setJobs((cur) => {
        const next = { ...cur }
        delete next[kind]
        return next
      }),
    [],
  )

  return <Ctx.Provider value={{ jobs, track, dismiss }}>{children}</Ctx.Provider>
}

// eslint-disable-next-line react-refresh/only-export-components
export function useJobs(): JobsContext {
  const ctx = useContext(Ctx)
  if (!ctx) throw new Error('useJobs must be used inside <JobsProvider>')
  return ctx
}
