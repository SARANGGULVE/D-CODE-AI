import { useEffect, useState } from 'react'
import { api } from '../api'

/** Forecast-tier tabs (All, T0, T1, T2, T3; T11/T12 are hidden by the server) with design counts, like the Sales Forecasting page.
 *  Hidden when the company API does not provide tiers. */
export default function TierTabs({
  value,
  onChange,
  indexed = 'all',
}: {
  value: string
  onChange: (tier: string) => void
  indexed?: 'all' | 'indexed' | 'pending'
}) {
  const [tiers, setTiers] = useState<{ tier: string; count: number }[]>([])

  useEffect(() => {
    api.tiers(indexed).then(setTiers).catch(() => setTiers([]))
  }, [indexed])

  if (!tiers.length) return null
  return (
    <div className="segmented wide tier-tabs">
      <button className={value === '' ? 'on' : ''} onClick={() => onChange('')}>
        All
      </button>
      {tiers.map((t) => (
        <button key={t.tier} className={value === t.tier ? 'on' : ''} onClick={() => onChange(t.tier)}>
          {t.tier}
          <span className="count">{t.count}</span>
        </button>
      ))}
    </div>
  )
}
