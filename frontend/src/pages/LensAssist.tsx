import { useEffect, useMemo, useState } from 'react'
import { api, type CatalogItem } from '../api'
import JobPanel from '../components/JobPanel'
import { useJobs } from '../jobs'
import { Empty, ErrorNote, PageHeader } from '../components/ui'

type LensLink = { lens_url: string; preloaded: boolean; image: string }

// Same rules as the server (assisted.py): pasted text -> unique listing links, Google's own pages ignored.
const URL_RE = /https?:\/\/[^\s<>"'()[\]]+/g
const GOOGLE_RE = /(^|\.)(google\.[a-z.]+|gstatic\.com|googleusercontent\.com|googleapis\.com)$/

function countLinks(text: string): number {
  const urls = new Set<string>()
  for (const raw of text.match(URL_RE) ?? []) {
    try {
      let u = new URL(raw.replace(/[.,;]+$/, ''))
      if (GOOGLE_RE.test(u.hostname) && u.pathname === '/url') u = new URL(u.searchParams.get('q') ?? u.searchParams.get('url') ?? '')
      if (!GOOGLE_RE.test(u.hostname)) urls.add(u.href)
    } catch {
      /* not a valid URL */
    }
  }
  return urls.size
}

async function copyImage(src: string): Promise<void> {
  const blob = await (await fetch(src)).blob()
  const bitmap = await createImageBitmap(blob) // clipboard only takes PNG, so convert
  const canvas = Object.assign(document.createElement('canvas'), { width: bitmap.width, height: bitmap.height })
  canvas.getContext('2d')!.drawImage(bitmap, 0, 0)
  const png = await new Promise<Blob>((ok, fail) => canvas.toBlob((b) => (b ? ok(b) : fail(new Error('PNG failed'))), 'image/png'))
  await navigator.clipboard.write([new ClipboardItem({ 'image/png': png })])
}

export default function LensAssist() {
  const [q, setQ] = useState('')
  const [items, setItems] = useState<CatalogItem[]>([])
  const [design, setDesign] = useState<CatalogItem | null>(null)
  const [link, setLink] = useState<LensLink | null>(null)
  const [copied, setCopied] = useState(false)
  const [links, setLinks] = useState('')
  const [withEvidence, setWithEvidence] = useState(true)
  const { jobs, track, dismiss } = useJobs()  // kept app-wide: survives switching pages
  const jobId = jobs.lens ?? null
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const found = useMemo(() => countLinks(links), [links])

  useEffect(() => {
    const t = setTimeout(() => {
      api
        .catalog({ q, indexed: 'indexed', limit: 120 })
        .then((d) => setItems(d.items))
        .catch((e) => setError(e.message))
    }, 250)
    return () => clearTimeout(t)
  }, [q])

  useEffect(() => {
    setLink(null)
    setCopied(false)
    if (design) api.lensLink(design.design_id).then(setLink).catch((e) => setError(e.message))
  }, [design])

  const openLens = async () => {
    if (!link) return
    if (!link.preloaded) {
      try {
        await copyImage(link.image)
        setCopied(true)
      } catch {
        setError('Could not copy the image - save it from the catalog and upload it to Google Lens yourself.')
      }
    }
    window.open(link.lens_url, '_blank', 'noopener')
  }

  const check = async () => {
    if (!design) return
    setBusy(true)
    setError(null)
    try {
      track('lens', (await api.lensCheck(design.design_id, links, withEvidence)).id)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <PageHeader title="Google Lens (assisted)">
        You run the Google Lens search in your own browser and pick the suspicious listings; the tool downloads them,
        judges each one against the design, and captures the listing page as evidence. No automated queries are sent
        to Google.
      </PageHeader>
      <ErrorNote error={error} />

      {design ? (
        <div className="card lens-steps">
          <img className="lens-design" src={design.image} alt={design.design_id} />
          <div className="lens-body">
            <div className="toolbar">
              <b>{design.design_id}</b>
              <span className="muted">{design.profile?.garment_type}</span>
              <button className="btn btn-ghost" onClick={() => { setDesign(null); dismiss('lens'); setLinks('') }}>
                Change design
              </button>
            </div>

            <h3>1. Search with Google Lens</h3>
            <div className="actions-row">
              <button className="btn btn-primary" disabled={!link} onClick={openLens}>
                {link?.preloaded === false ? 'Copy image & open Google Lens ↗' : 'Open in Google Lens ↗'}
              </button>
            </div>
            <p className="muted small">
              {link?.preloaded === false
                ? copied
                  ? 'The image is on your clipboard: click the Google Lens page and press Ctrl+V.'
                  : 'This design has no public image URL, so the image is copied to your clipboard to paste into Lens.'
                : 'Lens opens in a new tab already showing results for this design. Check "Exact matches" and the visual matches.'}
            </p>

            <h3>2. Paste the listings that look like copies</h3>
            <textarea
              className="input lens-links"
              placeholder={'Paste product page or image links, one per line (any text is fine; links are picked out).\nhttps://www.example-shop.com/product/rose-kurta-set'}
              value={links}
              onChange={(e) => setLinks(e.target.value)}
            />
            <div className="toolbar">
              <span className="muted small">{found} listing link{found === 1 ? '' : 's'} found</span>
              <label className="check">
                <input type="checkbox" checked={withEvidence} onChange={(e) => setWithEvidence(e.target.checked)} />
                Generate legal evidence packs
              </label>
              <button className="btn btn-primary" disabled={!found || busy} onClick={check}>
                {busy ? 'Starting…' : `3. Check ${found || ''} listing${found === 1 ? '' : 's'}`}
              </button>
            </div>
          </div>
        </div>
      ) : (
        <>
          <div className="toolbar">
            <input className="input" placeholder="Filter indexed designs…" value={q} onChange={(e) => setQ(e.target.value)} />
            <span className="muted small">Choose the design to search for.</span>
          </div>
          {items.length === 0 ? (
            <Empty>No indexed designs yet. Run `uv run d-code-ai index` first.</Empty>
          ) : (
            <div className="grid">
              {items.map((d) => (
                <button key={d.design_id} className="design selectable" onClick={() => setDesign(d)}>
                  <img src={d.image} alt={d.design_id} loading="lazy" />
                  <div className="design-meta">
                    <b>{d.design_id}</b>
                  {d.tier && <span className="tier-badge">{d.tier}</span>}
                  </div>
                  <div className="design-sub">{d.profile?.garment_type ?? '—'}</div>
                </button>
              ))}
            </div>
          )}
        </>
      )}

      {jobId && <JobPanel jobId={jobId} />}
    </>
  )
}
