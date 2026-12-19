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
  suggested: 'Likely moments found; the family picks one',
  speech_only: 'Said, but not clearly seen',
  needs_confirmation: 'Needs the family to confirm',
  conflict: 'Her words and the video disagree',
}

const frameMs = (id: string) => Number(id.slice(1))

const LEVEL: Record<string, string> = {
  verified: 'Verified',
  suggested: 'Suggested',
  unresolved: 'Unresolved',
}

const CHANNEL: Record<string, string> = {
  action: 'Action matches',
  ingredient: 'Food matches',
  state: 'Look matches',
  temporal: 'Close in time',
  sequence: 'Right order',
  place: 'Right pan or bowl',
  continuity: 'Same scene',
  visibility: 'Clearly visible',
}

/** Everything behind one step, with the naive same-time frame next to the one we chose. */
export function WhyStep({ jobId, step, evidence }: { jobId: string; step: Step; evidence: Evidence }) {
  const said = evidence.speech
  const seen = evidence.visual
  const naive = evidence.same_time_frame_id
  const chosen = seen?.best_frame_id ?? null
  const familyPick = step.status === 'linked' && (evidence.level === 'suggested' || evidence.level === 'unresolved') && !!chosen
  const ranked = evidence.candidates?.find(c => c.best_frame_id === chosen) ?? (chosen ? undefined : evidence.candidates?.[0])
  const declined = evidence.level === 'suggested' && step.status === 'needs_confirmation' && !chosen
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

      {naive && step.status !== 'linked' ? (
        <div className="compare">
          <figure>
            <img src={api.frame(jobId, naive)} alt={`Frame at the time of her words, ${fmt(frameMs(naive))}`} />
            <figcaption><strong>At her words</strong> · {secs(frameMs(naive))}<span>What you'd get by matching the timestamp</span></figcaption>
          </figure>
          <figure className={chosen ? 'chosen' : 'none'}>
            {chosen ? <img src={api.frame(jobId, chosen)} alt={`Frame we linked, ${fmt(frameMs(chosen))}`} /> : <div className="noframe">We did not pick a frame</div>}
            <figcaption><strong>What she meant</strong>{chosen && <span className="frame-time">{secs(frameMs(chosen))}</span>}<span>{chosen ? (chosen === naive ? 'Same moment as her words' : 'The moment her words point to') : STATUS[step.status]}</span></figcaption>
          </figure>
        </div>
      ) : null}

      {!seen && !declined && evidence.level === 'suggested' && evidence.candidates?.length ? (
        <div className="cands">
          <p className="fine">Possible moments, best first. These are suggestions, not links.</p>
          <div className="cand-row">
            {evidence.candidates.map((c, k) => (
              <figure key={c.best_frame_id}>
                <img src={api.frame(jobId, c.best_frame_id)} alt={`Candidate ${k + 1}, ${fmt(c.interval_ms[0])}`} />
                <figcaption>{k + 1} · {secs(c.interval_ms[0])} · {c.total.toFixed(2)}</figcaption>
              </figure>
            ))}
          </div>
        </div>
      ) : null}

      <dl>
        {evidence.level ? <><dt>Engine level</dt><dd><span className={`level ${evidence.level}`}>{LEVEL[evidence.level]}</span>
          {evidence.level_before_verify && evidence.level_before_verify !== evidence.level ? <span className="fine"> · was {LEVEL[evidence.level_before_verify].toLowerCase()} before a second look</span> : null}</dd></> : null}
        {evidence.verification ? <><dt>Second look</dt><dd>{evidence.verification.choice === null ? 'No candidate convincing' : `Chose moment ${evidence.verification.choice + 1}`}{evidence.verification.reason ? ` — ${evidence.verification.reason}` : ''}</dd></> : null}
        <dt>Status</dt><dd>{familyPick ? 'Frame chosen by family' : declined ? 'All suggestions declined' : evidence.confirmation.status !== 'none' ? `Family confirmed${evidence.confirmation.value ? `: ${evidence.confirmation.value}` : ''}` : STATUS[step.status]}</dd>
        {said ? <><dt>She said it</dt><dd>{secs(said.interval_ms[0])} – {secs(said.interval_ms[1])}</dd></> : null}
        {said?.ref_word && said.ref_ms ? <><dt>Pointing word</dt><dd><span lang="hi">“{said.ref_word.replace(/[.,।]/g, '')}”</span> at {(said.ref_ms[0] / 1000).toFixed(1)} s</dd></> : null}
        {seen ? <><dt>We see it</dt><dd>{secs(seen.interval_ms[0])} – {secs(seen.interval_ms[1])}</dd></> : null}
        {off !== null ? <><dt>Gap</dt><dd>clip starts {Math.abs(off / 1000).toFixed(1)} s {off < 0 ? 'before' : 'after'} {said?.ref_word ? `“${said.ref_word.replace(/[.,।]/g, '')}”` : 'her words'}</dd></> : null}
        {seen?.cue ? <><dt>Visible</dt><dd>{seen.cue}</dd></> : null}
        {evidence.boundary && <><dt>Addition</dt><dd>{evidence.boundary.action} · {secs(evidence.boundary.ms)}</dd></>}
        <dt>Why</dt><dd>{(familyPick || declined) ? step.reason : evidence.reason || step.reason || '—'}</dd>
        <dt>Amount</dt>
        <dd>{q.source === 'unknown' ? (q.derivation ?? 'Not known') : <>{q.text}{q.grams ? ` ≈ ${q.grams} g` : ''} <span className="fine">· {SOURCE[q.source]}{q.derivation && q.source !== 'family' ? ` · ${q.derivation}` : ''}</span></>}</dd>
        {evidence.conflicts.map((c, i) => (
          <Fragment key={i}><dt>Conflict</dt><dd>She seemed to say <strong>{c.speech}</strong>; the video shows <strong>{c.vision}</strong>.</dd></Fragment>
        ))}
      </dl>
      {ranked && !declined ? (
        <details className="score">
          <summary>{familyPick ? 'How the chosen moment scored' : 'How the best candidate scored'}</summary>
          <table className="channels">
            <tbody>
              {ranked.channels.map((c) => (
                <tr key={c.name} className={c.value === null ? 'missing' : ''}>
                  <th>{CHANNEL[c.name] ?? c.name}</th>
                  <td>{c.value === null ? 'no evidence' : c.value.toFixed(2)}{c.penalty ? ` · −${c.penalty.toFixed(2)}` : ''}</td>
                  <td className="fine">{c.note}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="fine">
            Score {ranked.total.toFixed(2)}: the weighted average of the signals we have
            ({ranked.support.toFixed(2)}), scaled by how many we have ({Math.round(ranked.coverage * 100)}%),
            minus penalties for clear contradictions. Missing signals lower coverage.
            {evidence.boundary ? ' This cue depends on repeated observations before and during the addition.' : ' Automatic links require a score of at least 0.70 and a clear lead.'} Scores are rule-based.
          </p>
        </details>
      ) : evidence.score && !declined && !evidence.level ? (
        <details className="score">
          <summary>{familyPick ? 'How the chosen moment scored' : 'How the best candidate scored'}</summary>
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
