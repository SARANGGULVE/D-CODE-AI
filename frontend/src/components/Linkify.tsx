import { Fragment } from 'react'

const URL_RE = /(https?:\/\/[^\s<>"'()[\]]+)/g
const TRAILING = /[.,;:!?]+$/

/** Text with every web address turned into a link that opens in a new tab. */
export default function Linkify({ text }: { text: string | null | undefined }) {
  if (!text) return null
  return (
    <>
      {text.split(URL_RE).map((part, i) => {
        if (i % 2 === 0) return <Fragment key={i}>{part}</Fragment>
        const tail = part.match(TRAILING)?.[0] ?? '' // "see https://x.com/p." -> link without the full stop
        const url = tail ? part.slice(0, -tail.length) : part
        return (
          <Fragment key={i}>
            <ExtLink href={url} />
            {tail}
          </Fragment>
        )
      })}
    </>
  )
}

export function ExtLink({ href, children }: { href: string; children?: React.ReactNode }) {
  return (
    <a className="ext-link" href={href} target="_blank" rel="noopener noreferrer">
      {children ?? href}
    </a>
  )
}
