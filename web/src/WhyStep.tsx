import { Fragment } from 'react'
import { api, fmt } from './api'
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
    <details className="why">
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
            <figcaption><strong>At her words</strong> · {fmt(frameMs(naive))}<span>What a same-time match would show</span></figcaption>
          </figure>
          <figure className={chosen ? 'chosen' : 'none'}>
            {chosen ? <img src={api.frame(jobId, chosen)} alt={`Frame we linked, ${fmt(frameMs(chosen))}`} /> : <div className="noframe">We did not pick a frame</div>}
            <figcaption><strong>What she meant</strong>{chosen ? ` · ${fmt(frameMs(chosen))}` : ''}<span>{chosen ? (chosen === naive ? 'Same moment as her words' : 'Chosen by temporal grounding') : STATUS[step.status]}</span></figcaption>
          </figure>
        </div>
      ) : null}

      <dl>
        <dt>Status</dt><dd>{evidence.confirmation.status !== 'none' ? `Family confirmed${evidence.confirmation.value ? `: ${evidence.confirmation.value}` : ''}` : STATUS[step.status]}</dd>
        {said ? <><dt>She said it</dt><dd>{fmt(said.interval_ms[0])}–{fmt(said.interval_ms[1])}</dd></> : null}
        {said?.ref_word && said.ref_ms ? <><dt>Pointing word</dt><dd><span lang="hi">“{said.ref_word.replace(/[.,।]/g, '')}”</span> at {(said.ref_ms[0] / 1000).toFixed(1)} s</dd></> : null}
        {seen ? <><dt>We see it</dt><dd>{fmt(seen.interval_ms[0])}–{fmt(seen.interval_ms[1])}</dd></> : null}
        {off !== null ? <><dt>Gap</dt><dd>{Math.abs(off / 1000).toFixed(1)} s {off < 0 ? 'before' : 'after'} {said?.ref_word ? 'the pointing word' : 'her words'}</dd></> : null}
        {seen?.cue ? <><dt>Visible</dt><dd>{seen.cue}</dd></> : null}
        <dt>Why</dt><dd>{evidence.reason || step.reason || '—'}</dd>
        {evidence.score ? (
          <>
            <dt>Match</dt>
            <dd>
              {evidence.score.total.toFixed(2)} = 0.45×{evidence.score.semantic.toFixed(2)} meaning + 0.25×{evidence.score.visibility.toFixed(2)} visibility
              + 0.20×{evidence.score.sequence.toFixed(2)} order + 0.10×{evidence.score.proximity.toFixed(2)} closeness
              <span className="fine"> · {evidence.score.margin >= 1 ? 'no other candidate moment' : `next different moment ${evidence.score.margin.toFixed(2)} lower`} · a heuristic, not a probability</span>
            </dd>
          </>
        ) : null}
        <dt>Amount</dt>
        <dd>{q.text ?? 'unknown'}{q.grams ? ` ≈ ${q.grams} g` : ''} <span className="fine">· {SOURCE[q.source]}{q.derivation ? ` · ${q.derivation}` : ''}</span></dd>
        {evidence.conflicts.map((c, i) => (
          <Fragment key={i}><dt>Conflict</dt><dd>She seemed to say <strong>{c.speech}</strong>; the video shows <strong>{c.vision}</strong>.</dd></Fragment>
        ))}
      </dl>
    </details>
  )
}
