import { useEffect, useState } from 'react'
import { api, type CatalogItem } from '../api'
import JobPanel from '../components/JobPanel'
import { useJobs } from '../jobs'
import TierTabs from '../components/TierTabs'
import { Empty, ErrorNote, PageHeader } from '../components/ui'

const MAX_SELECTED = 10

export default function Hunt() {
  const [q, setQ] = useState('')
  const [tier, setTier] = useState('')
  const [items, setItems] = useState<CatalogItem[]>([])
  const [selected, setSelected] = useState<string[]>([])
  const [withEvidence, setWithEvidence] = useState(true)
  const { jobs, track } = useJobs()  // kept app-wide: survives switching pages
  const jobId = jobs.hunt ?? null
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const t = setTimeout(() => {
      api
        .catalog({ q, indexed: 'indexed', tier, limit: 200 })
        .then((d) => setItems(d.items))
        .catch((e) => setError(e.message))
    }, 250)
    return () => clearTimeout(t)
  }, [q, tier])

  const toggle = (id: string) =>
    setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : s.length < MAX_SELECTED ? [...s, id] : s))

  const start = async () => {
    setBusy(true)
    setError(null)
    try {
      const job = await api.hunt(selected, withEvidence)
      track('hunt', job.id)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <PageHeader title="Hunt the web for copies">
        Google Lens runs on each design's photo in a visible Edge window (RPA). Every listing it shows is downloaded
        and checked by the Similarity Judge against that design; legal-action candidates get an evidence pack from the
        Legal Evidence Officer and a capture of the listing page. If Google asks for a check, complete it in the Edge
        window. Each design takes a few minutes.
      </PageHeader>

      <TierTabs value={tier} onChange={setTier} indexed="indexed" />
      <div className="toolbar sticky-bar">
        <input className="input" placeholder="Filter indexed designs…" value={q} onChange={(e) => setQ(e.target.value)} />
        <label className="check">
          <input type="checkbox" checked={withEvidence} onChange={(e) => setWithEvidence(e.target.checked)} />
          Generate legal evidence packs
        </label>
        <button className="btn btn-primary" disabled={!selected.length || busy} onClick={start}>
          {busy ? 'Starting…' : `Hunt ${selected.length || ''} design${selected.length === 1 ? '' : 's'}`}
        </button>
        {selected.length > 0 && (
          <span className="muted small">
            {selected.length} of {MAX_SELECTED} selected ·{' '}
            <button className="btn-link" onClick={() => setSelected([])}>
              Clear
            </button>
          </span>
        )}
      </div>
      <p className="muted small">
        Select up to {MAX_SELECTED}. Only indexed designs are listed.
      </p>

      <ErrorNote error={error} />
      {jobId && <JobPanel jobId={jobId} />}

      {items.length === 0 ? (
        <Empty>No indexed designs yet. Run `uv run d-code-ai index` first.</Empty>
      ) : (
        <div className="grid">
          {items.map((d) => {
            const on = selected.includes(d.design_id)
            return (
              <button key={d.design_id} className={`design selectable ${on ? 'selected' : ''}`} onClick={() => toggle(d.design_id)}>
                <img src={d.image} alt={d.design_id} loading="lazy" />
                <div className="design-meta">
                  <b>{d.design_id}</b>
                  {d.tier && <span className="tier-badge">{d.tier}</span>}
                  <span className="checkbox">{on ? '✓' : ''}</span>
                </div>
                <div className="design-sub">{d.profile?.garment_type ?? '—'}</div>
              </button>
            )
          })}
        </div>
      )}
    </>
  )
}
