import { useEffect, useState, type DragEvent } from 'react'
import { api } from '../api'
import JobPanel from '../components/JobPanel'
import { useJobs } from '../jobs'
import { ErrorNote, PageHeader } from '../components/ui'

const ACCEPT = ['image/jpeg', 'image/png', 'image/webp', 'image/bmp', 'image/gif', 'image/tiff']

export default function Scan() {
  const [files, setFiles] = useState<File[]>([])
  const [previews, setPreviews] = useState<string[]>([])
  const { jobs, track } = useJobs()  // kept app-wide: survives switching pages
  const jobId = jobs.scan ?? null
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [drag, setDrag] = useState(false)

  useEffect(() => {
    const urls = files.map((f) => URL.createObjectURL(f))
    setPreviews(urls)
    return () => urls.forEach((u) => URL.revokeObjectURL(u))
  }, [files])

  const add = (list: FileList | null) => {
    if (!list) return
    const imgs = Array.from(list).filter((f) => ACCEPT.includes(f.type))
    setFiles((prev) => [...prev, ...imgs])
  }

  const onDrop = (e: DragEvent) => {
    e.preventDefault()
    setDrag(false)
    add(e.dataTransfer.files)
  }

  const start = async () => {
    setBusy(true)
    setError(null)
    try {
      const job = await api.scan(files)
      track('scan', job.id)
      setFiles([])
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <PageHeader title="Scan suspect images">
        Upload screenshots, product photos or test-purchase photos. Each is compared against your indexed designs.
      </PageHeader>

      <label
        className={`dropzone ${drag ? 'drag' : ''}`}
        onDragOver={(e) => {
          e.preventDefault()
          setDrag(true)
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={onDrop}
      >
        <input type="file" accept={ACCEPT.join(',')} multiple hidden onChange={(e) => add(e.target.files)} />
        <strong>Drop images here</strong> or click to choose
        <span className="muted">JPG, PNG, WEBP · several at once</span>
      </label>

      {files.length > 0 && (
        <div className="card">
          <div className="thumbs">
            {previews.map((src, i) => (
              <div key={src} className="thumb">
                <img src={src} alt={files[i]?.name} />
                <button aria-label="Remove" onClick={() => setFiles((f) => f.filter((_, j) => j !== i))}>
                  ×
                </button>
              </div>
            ))}
          </div>
          <div className="actions-row">
            <button className="btn btn-primary" onClick={start} disabled={busy}>
              {busy ? 'Uploading…' : `Scan ${files.length} image${files.length > 1 ? 's' : ''}`}
            </button>
            <button className="btn btn-ghost" onClick={() => setFiles([])}>
              Clear
            </button>
          </div>
        </div>
      )}

      <ErrorNote error={error} />
      {jobId && <JobPanel jobId={jobId} />}
    </>
  )
}
