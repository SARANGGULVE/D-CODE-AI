// Typed client for the Python API (src/d_code_ai/server.py).

export type Decision = 'legal_action_candidate' | 'manual_review' | 'no_match'

export interface Stats {
  designs_total: number
  designs_indexed: number
  reports: number
  legal_threshold: number
  review_threshold: number
  models: { analyst: string; judge: string; text: string }
  company: string
  api_key_set: boolean
  rpa_lens: boolean
  catalog_sync: { time?: string; new?: string[]; indexed?: string[]; pending?: string[]; every_hours: number }
}

export interface DesignProfile {
  garment_type: string
  primary_motifs: string[]
  pattern_type: string
  color_palette: string[]
  layout_and_placement: string
  typography: string
  distinctive_elements: string[]
  summary: string
}

export interface CatalogItem {
  design_id: string
  image: string
  indexed: boolean
  tier: string // forecast tier: T0, T1, T2, T3, T11, T12 ('' = none)
  metadata: Record<string, string | boolean | null>
  profile: DesignProfile | null
}

export interface Job {
  id: string
  kind: 'scan' | 'hunt' | 'lens' | 'sync'
  status: 'queued' | 'running' | 'done' | 'failed'
  created_at: string
  finished_at: string | null
  log: string[]
  report_id: string | null
  error: string | null
  summary: Partial<Record<Decision | 'checked', number>>
}

export interface ReportSummary {
  id: string
  created: string
  top_score: number | null
  checked: number
  legal_action_candidate: number
  manual_review: number
  no_match: number
}

export interface EvidencePack {
  case_title: string
  executive_summary: string
  similarity_findings: string[]
  copied_elements_table: string[]
  evidence_to_preserve: string[]
  recommended_actions: string[]
  platform_takedown_draft: string
  cease_and_desist_outline: string
  caveats: string[]
}

export interface MatchResult {
  suspect: {
    suspect_id: string
    path: string
    sha256: string
    source_url: string
    page_url: string
    found_by?: string
    image_from?: string
    target_design?: string
    title: string
    retrieved_at: string
  }
  design_id: string
  design_path: string
  design_image: string
  suspect_image: string
  fingerprint_similarity: number
  description_similarity: number
  ai_score: number
  final_score: number
  decision: Decision
  verdict: {
    aspect_scores: Record<string, number>
    copied_elements: string[]
    differences: string[]
    is_same_design_reproduced: boolean
    generic_elements_only: boolean
    reasoning: string
  }
  evidence: EvidencePack | null
  evidence_files?: { name: string; url: string }[] // case folder: images, listing screenshot/HTML, case.md
}

export interface ReportDetail {
  id: string
  created: string
  results: MatchResult[]
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init)
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`
    try {
      const body = await res.json()
      if (body?.detail) detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
    } catch {
      /* not JSON */
    }
    throw new Error(detail)
  }
  return res.json() as Promise<T>
}

export const api = {
  stats: () => request<Stats>('/api/stats'),
  catalog: (params: { q?: string; indexed?: 'all' | 'indexed' | 'pending'; tier?: string; offset?: number; limit?: number }) => {
    const qs = new URLSearchParams()
    Object.entries(params).forEach(([k, v]) => v !== undefined && v !== '' && qs.set(k, String(v)))
    return request<{ total: number; items: CatalogItem[] }>(`/api/catalog?${qs}`)
  },
  scan: (files: File[]) => {
    const form = new FormData()
    files.forEach((f) => form.append('files', f))
    return request<Job>('/api/scan', { method: 'POST', body: form })
  },
  hunt: (design_ids: string[], with_evidence = true) =>
    request<Job>('/api/hunt', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ design_ids, with_evidence }),
    }),
  lensLink: (design_id: string) =>
    request<{ design_id: string; lens_url: string; preloaded: boolean; image: string }>(`/api/lens/${encodeURIComponent(design_id)}`),
  lensCheck: (design_id: string, links: string, with_evidence = true) =>
    request<Job>('/api/lens', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ design_id, links, with_evidence }),
    }),
  tiers: (indexed: 'all' | 'indexed' | 'pending' = 'all') =>
    request<{ tier: string; count: number }[]>(`/api/tiers?indexed=${indexed}`),
  syncCatalog: () => request<Job>('/api/catalog/sync', { method: 'POST' }),
  jobs: () => request<Omit<Job, 'log'>[]>('/api/jobs'),
  job: (id: string) => request<Job>(`/api/jobs/${id}`),
  reports: () => request<ReportSummary[]>('/api/reports'),
  report: (id: string) => request<ReportDetail>(`/api/reports/${id}`),
}

export const DECISION_LABEL: Record<Decision, string> = {
  legal_action_candidate: 'Legal action',
  manual_review: 'Manual review',
  no_match: 'No match',
}

export function formatDate(iso: string): string {
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}
