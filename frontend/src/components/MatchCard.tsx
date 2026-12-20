import { useState } from 'react'
import type { MatchResult } from '../api'
import { Bar, DecisionBadge, ScoreRing } from './ui'
import Linkify, { ExtLink } from './Linkify'

const ASPECT_LABEL: Record<string, string> = {
  motif_and_artwork: 'Motif & artwork',
  composition_and_placement: 'Composition & placement',
  color_palette: 'Colour palette',
  pattern_and_texture: 'Pattern & texture',
  typography: 'Typography',
  distinctive_details: 'Distinctive details',
}

const FOUND_BY: Record<string, string> = {
  'google_lens_rpa:exact': 'Google Lens - exact match',
  'google_lens_rpa:visual': 'Google Lens - visual match',
  'google_lens:assisted': 'Google Lens (assisted)',
}

/** One suspect vs our closest design: images side by side, scores, the judge's findings and evidence. */
export default function MatchCard({ m }: { m: MatchResult }) {
  const [open, setOpen] = useState(m.decision === 'legal_action_candidate')
  const listing = m.suspect.page_url || m.suspect.source_url

  return (
    <article className={`card match match-${m.decision}`}>
      <div className="match-top">
        <div className="pair">
          <figure>
            <img src={m.design_image} alt={`Our design ${m.design_id}`} loading="lazy" />
            <figcaption>
              <span className="tag">Ours</span> {m.design_id}
            </figcaption>
          </figure>
          <figure>
            <img src={m.suspect_image} alt="Suspect product" loading="lazy" />
            <figcaption>
              <span className="tag tag-suspect">Suspect</span> {m.suspect.title || m.suspect.suspect_id}
            </figcaption>
          </figure>
        </div>

        <div className="match-side">
          <ScoreRing score={m.final_score} decision={m.decision} />
          <DecisionBadge decision={m.decision} />
          <dl className="mini-stats">
            <dt>AI visual</dt>
            <dd>{m.ai_score}%</dd>
            <dt>Pixel fingerprint</dt>
            <dd>{m.fingerprint_similarity}%</dd>
            <dt>Same design reproduced</dt>
            <dd>{m.verdict.is_same_design_reproduced ? 'Yes' : 'No'}</dd>
            {m.suspect.found_by && (
              <>
                <dt>Found by</dt>
                <dd>{FOUND_BY[m.suspect.found_by] ?? m.suspect.found_by}</dd>
              </>
            )}
            {m.suspect.image_from === 'google_lens_thumbnail' && (
              <>
                <dt>Suspect image</dt>
                <dd title="The website refused the download, so Google Lens' thumbnail of the listing was judged">
                  Lens thumbnail
                </dd>
              </>
            )}
          </dl>
          {listing && (
            <a className="link" href={listing} target="_blank" rel="noreferrer noopener">
              View listing ↗
            </a>
          )}
          <button className="btn btn-ghost" onClick={() => setOpen((o) => !o)}>
            {open ? 'Hide details' : 'Show details'}
          </button>
        </div>
      </div>

      {open && (
        <div className="match-detail">
          <section>
            <h3>Aspect scores</h3>
            {Object.entries(m.verdict.aspect_scores).map(([k, v]) => (
              <Bar key={k} label={ASPECT_LABEL[k] ?? k} value={v} />
            ))}
          </section>
          <section>
            <h3>Copied elements</h3>
            <List items={m.verdict.copied_elements} />
            <h3>Differences</h3>
            <List items={m.verdict.differences} />
            <h3>Examiner reasoning</h3>
            <p>
              <Linkify text={m.verdict.reasoning} />
            </p>
          </section>
          <section className="provenance">
            <h3>Provenance</h3>
            <dl>
              <dt>Image SHA-256</dt>
              <dd className="mono">{m.suspect.sha256}</dd>
              <dt>Retrieved</dt>
              <dd>{m.suspect.retrieved_at || '—'}</dd>
              <dt>Image URL</dt>
              <dd className="mono break">
                {m.suspect.source_url ? <ExtLink href={m.suspect.source_url} /> : 'local upload'}
              </dd>
              <dt>Listing page</dt>
              <dd className="mono break">{m.suspect.page_url ? <ExtLink href={m.suspect.page_url} /> : '—'}</dd>
            </dl>
          </section>
          {m.evidence && <Evidence e={m.evidence} />}
        </div>
      )}
    </article>
  )
}

function List({ items }: { items: string[] }) {
  if (!items.length) return <p className="muted">None noted.</p>
  return (
    <ul>
      {items.map((x, i) => (
        <li key={i}>
          <Linkify text={x} />
        </li>
      ))}
    </ul>
  )
}

function Evidence({ e }: { e: NonNullable<MatchResult['evidence']> }) {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    await navigator.clipboard.writeText(e.platform_takedown_draft)
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }
  return (
    <section className="evidence">
      <h3>Evidence pack · {e.case_title}</h3>
      <p>
        <Linkify text={e.executive_summary} />
      </p>
      <div className="two-col">
        <div>
          <h4>Similarity findings</h4>
          <List items={e.similarity_findings} />
        </div>
        <div>
          <h4>Copied elements (ours → theirs)</h4>
          <List items={e.copied_elements_table} />
        </div>
      </div>
      <div className="two-col">
        <div>
          <h4>Evidence to preserve</h4>
          <List items={e.evidence_to_preserve} />
        </div>
        <div>
          <h4>Recommended actions</h4>
          <List items={e.recommended_actions} />
        </div>
      </div>
      <div className="draft-head">
        <h4>Draft takedown notice</h4>
        <button className="btn btn-ghost" onClick={copy}>
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
      <pre className="draft">
        <Linkify text={e.platform_takedown_draft} />
      </pre>
      <h4>Cease-and-desist outline</h4>
      <p className="pre-wrap">
        <Linkify text={e.cease_and_desist_outline} />
      </p>
      <div className="alert alert-warn">
        <List items={e.caveats} />
      </div>
    </section>
  )
}
