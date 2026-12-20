import type { ReactNode } from 'react'
import { DECISION_LABEL, type Decision } from '../api'

export function DecisionBadge({ decision }: { decision: Decision }) {
  return <span className={`badge badge-${decision}`}>{DECISION_LABEL[decision]}</span>
}

export function ScoreRing({ score, decision }: { score: number; decision: Decision }) {
  return (
    <div className={`score score-${decision}`} title="Final similarity score">
      <span className="score-value">{Math.round(score)}</span>
      <span className="score-unit">%</span>
    </div>
  )
}

export function Bar({ label, value }: { label: string; value: number }) {
  return (
    <div className="bar">
      <div className="bar-head">
        <span>{label}</span>
        <span className="num">{Math.round(value)}</span>
      </div>
      <div className="bar-track">
        <div className="bar-fill" style={{ width: `${Math.max(0, Math.min(100, value))}%` }} />
      </div>
    </div>
  )
}

export function PageHeader({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <header className="page-header">
      <h1>{title}</h1>
      {children && <div className="page-sub">{children}</div>}
    </header>
  )
}

export function ErrorNote({ error }: { error: string | null }) {
  if (!error) return null
  return <div className="alert alert-error">{error}</div>
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty">{children}</div>
}
