import { Fragment } from 'react'
import { api, fmt, secs } from './api'
import type { Evidence, Step } from './types'

const SOURCE: Record<string, string> = {
  spoken: 'Said in the video',
  family: 'Confirmed by the family',
  unknown: 'Not known',
}

const STATUS: Record<string, string> = {
  linked: 'Linked to a visible moment',
  speech_only: 'Said, but not clearly seen',
  needs_confirmation: 'Needs the family to confirm',
  conflict: 'Her words and the video disagree',
}

const frameMs = (id: string) => Number(id.slice(1))

/** Everything behind one step, with the naive same-time frame next to the one we chose. */
export function WhyStep({ jobId, step, evidence }: { jobId: string; step: Step; evidence: Evidence }) {
  const said = evidence.speech
  const seen = evidence.visual
  const naive = evidence.same_time_frame_id
  const chosen = seen?.best_frame_id ?? null
  const off = evidence.offset_ms
  const q = evidence.quantity

  return (
    <details className="why" open={step.status === 'linked'}>
      <summary>Why this step?</summary>

      {said ? (
        <div className="why-quote">
          <p lang="hi" className="q">“{said.quote}”</p>
          <p className="q-en">{said.meaning ? `“${said.meaning}”` : 'English meaning not available.'}</p>
        </div>
      ) : null}

      {naive ? (
        <div className="compare">
          <figure>
            <img src={api.frame(jobId, naive)} alt={`Frame at the time of her words, ${fmt(frameMs(naive))}`} />
            <figcaption><strong>At her words</strong> · {secs(frameMs(naive))}<span>What you'd get by matching the timestamp</span></figcaption>
          </figure>
          <figure className={chosen ? 'chosen' : 'none'}>
            {chosen ? <img src={api.frame(jobId, chosen)} alt={`Frame we linked, ${fmt(frameMs(chosen))}`} /> : <div className="noframe">We did not pick a frame</div>}
            <figcaption><strong>What she meant</strong>{chosen ? ` · ${secs(frameMs(chosen))}` : ''}<span>{chosen ? (chosen === naive ? 'Same moment as her words' : 'The moment her words point to') : STATUS[step.status]}</span></figcaption>
          </figure>
        </div>
      ) : null}

      <dl>
        <dt>Status</dt><dd>{evidence.confirmation.status !== 'none' ? `Family confirmed${evidence.confirmation.value ? `: ${evidence.confirmation.value}` : ''}` : STATUS[step.status]}</dd>
        {said ? <><dt>She said it</dt><dd>{secs(said.interval_ms[0])} – {secs(said.interval_ms[1])}</dd></> : null}
        {said?.ref_word && said.ref_ms ? <><dt>Pointing word</dt><dd><span lang="hi">“{said.ref_word.replace(/[.,।]/g, '')}”</span> at {(said.ref_ms[0] / 1000).toFixed(1)} s</dd></> : null}
        {seen ? <><dt>We see it</dt><dd>{secs(seen.interval_ms[0])} – {secs(seen.interval_ms[1])}</dd></> : null}
        {off !== null ? <><dt>Gap</dt><dd>shown {Math.abs(off / 1000).toFixed(1)} s {off < 0 ? 'before' : 'after'} {said?.ref_word ? `“${said.ref_word.replace(/[.,।]/g, '')}”` : 'her words'}</dd></> : null}
        {seen?.cue ? <><dt>Visible</dt><dd>{seen.cue}</dd></> : null}
        <dt>Why</dt><dd>{evidence.reason || step.reason || '—'}</dd>
        <dt>Amount</dt>
        <dd>{q.source === 'unknown' ? (q.derivation ?? 'Not known') : <>{q.text}{q.grams ? ` ≈ ${q.grams} g` : ''} <span className="fine">· {SOURCE[q.source]}{q.derivation && q.source !== 'family' ? ` · ${q.derivation}` : ''}</span></>}</dd>
        {evidence.conflicts.map((c, i) => (
          <Fragment key={i}><dt>Conflict</dt><dd>She seemed to say <strong>{c.speech}</strong>; the video shows <strong>{c.vision}</strong>.</dd></Fragment>
        ))}
      </dl>
      {evidence.score ? (
        <details className="score">
          <summary>How the match was scored</summary>
          <p className="fine">
            {evidence.score.total.toFixed(2)} = 0.45 × {evidence.score.semantic.toFixed(2)} (fits her words)
            + 0.25 × {evidence.score.visibility.toFixed(2)} (clearly visible) + 0.20 × {evidence.score.sequence.toFixed(2)} (right order)
            + 0.10 × {evidence.score.proximity.toFixed(2)} (close in time).{' '}
            {evidence.score.margin >= 1 ? 'No other moment qualified.' : `The next different moment scored ${evidence.score.margin.toFixed(2)} lower.`}{' '}
            We link only above 0.65 with a clear lead; otherwise we ask the family. These are rule-based scores, not probabilities.
          </p>
        </details>
      ) : null}
    </details>
  )
}
