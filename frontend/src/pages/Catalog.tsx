import { useEffect, useState } from 'react'
import { api, type CatalogItem, type Stats } from '../api'
import JobPanel from '../components/JobPanel'
import TierTabs from '../components/TierTabs'
import { useJobs } from '../jobs'
import { Empty, ErrorNote, PageHeader } from '../components/ui'

const PAGE = 48

export default function Catalog() {
  const [q, setQ] = useState('')
  const [filter, setFilter] = useState<'all' | 'indexed' | 'pending'>('all')
  const [tier, setTier] = useState('')
  const [offset, setOffset] = useState(0)
  const [data, setData] = useState<{ total: number; items: CatalogItem[] } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [selected, setSelected] = useState<CatalogItem | null>(null)
  const [stats, setStats] = useState<Stats | null>(null)
  const { jobs, track } = useJobs()

  useEffect(() => {
    api.stats().then(setStats).catch(() => {})
  }, [jobs.sync])

  const syncNow = async () => {
    try {
      track('sync', (await api.syncCatalog()).id)
    } catch (e) {
      setError((e as Error).message)
    }
  }

  useEffect(() => {
    const t = setTimeout(() => {
      api
        .catalog({ q, indexed: filter, tier, offset, limit: PAGE })
        .then((d) => {
          setData(d)
          setError(null)
        })
        .catch((e) => setError(e.message))
    }, 250)
    return () => clearTimeout(t)
  }, [q, filter, tier, offset])

  return (
    <>
      <PageHeader title="Catalog">Your company's designs. Indexed designs have an AI profile and can be matched.</PageHeader>
      <div className="toolbar">
        <button className="btn btn-primary" onClick={syncNow}>
          Sync new designs
        </button>
        <span className="muted small">
          New designs from the live catalog are downloaded and indexed automatically
          {stats?.catalog_sync.every_hours ? ` every ${stats.catalog_sync.every_hours} h` : ''}.
          {stats?.catalog_sync.time &&
            ` Last sync ${new Date(stats.catalog_sync.time).toLocaleString()}: ${stats.catalog_sync.new?.length ?? 0} new, ` +
              `${stats.catalog_sync.indexed?.length ?? 0} indexed` +
              (stats.catalog_sync.pending?.length ? `, ${stats.catalog_sync.pending.length} waiting` : '') +
              '.'}
        </span>
      </div>
      {jobs.sync && <JobPanel jobId={jobs.sync} />}
      <TierTabs
        value={tier}
        onChange={(t) => {
          setTier(t)
          setOffset(0)
        }}
      />
      <div className="toolbar">
        <input
          className="input"
          placeholder="Search style, colour, fabric, motif…"
          value={q}
          onChange={(e) => {
            setQ(e.target.value)
            setOffset(0)
          }}
        />
        <div className="segmented">
          {(['all', 'indexed', 'pending'] as const).map((f) => (
            <button
              key={f}
              className={filter === f ? 'on' : ''}
              onClick={() => {
                setFilter(f)
                setOffset(0)
              }}
            >
              {f === 'pending' ? 'Not indexed' : f[0].toUpperCase() + f.slice(1)}
            </button>
          ))}
        </div>
        {data && <span className="muted">{data.total.toLocaleString()} designs</span>}
      </div>
      <ErrorNote error={error} />

      {data && data.items.length === 0 && <Empty>No designs match.</Empty>}
      <div className="grid">
        {data?.items.map((d) => (
          <button key={d.design_id} className="design" onClick={() => setSelected(d)}>
            <img src={d.image} alt={d.design_id} loading="lazy" />
            <div className="design-meta">
              <b>{d.design_id}</b>
                  {d.tier && <span className="tier-badge">{d.tier}</span>}
              <span className={d.indexed ? 'dot dot-on' : 'dot'} title={d.indexed ? 'Indexed' : 'Not indexed'} />
            </div>
            <div className="design-sub">
              {[d.metadata.subCategory, d.metadata.colour].filter(Boolean).join(' · ') || '—'}
            </div>
          </button>
        ))}
      </div>

      {data && data.total > PAGE && (
        <div className="pager">
          <button className="btn" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>
            ← Previous
          </button>
          <span className="muted">
            {offset + 1}–{Math.min(offset + PAGE, data.total)} of {data.total}
          </span>
          <button className="btn" disabled={offset + PAGE >= data.total} onClick={() => setOffset(offset + PAGE)}>
            Next →
          </button>
        </div>
      )}

      {selected && <DesignModal item={selected} onClose={() => setSelected(null)} />}
    </>
  )
}

function DesignModal({ item, onClose }: { item: CatalogItem; onClose: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const p = item.profile
  const meta = Object.entries(item.metadata).filter(([k, v]) => v !== '' && v !== null && k !== 'image')
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()} role="dialog" aria-label={item.design_id}>
        <button className="modal-close" onClick={onClose} aria-label="Close">
          ×
        </button>
        <img src={item.image} alt={item.design_id} />
        <div className="modal-body">
          <h2>{item.design_id}</h2>
          {p ? (
            <>
              <p>{p.summary}</p>
              <h4>Distinctive elements</h4>
              <ul>
                {p.distinctive_elements.map((x, i) => (
                  <li key={i}>{x}</li>
                ))}
              </ul>
              <h4>Motifs</h4>
              <p>{p.primary_motifs.join(', ')}</p>
              <h4>Colours</h4>
              <p>{p.color_palette.join(', ')}</p>
            </>
          ) : (
            <div className="alert alert-warn">Not indexed yet. Run `uv run d-code-ai index` to profile it.</div>
          )}
          <h4>Catalog record</h4>
          <dl className="kv">
            {meta.map(([k, v]) => (
              <div key={k}>
                <dt>{k}</dt>
                <dd>{String(v)}</dd>
              </div>
            ))}
          </dl>
        </div>
      </div>
    </div>
  )
}
