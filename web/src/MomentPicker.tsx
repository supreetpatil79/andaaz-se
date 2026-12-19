import { useState } from 'react'
import { api, secs } from './api'
import type { Answer, Question } from './types'

type Props = {
  jobId: string
  question: Question
  answer?: Answer
  onSaved: () => Promise<void>
}

export function MomentPicker({ jobId, question, answer, onSaved }: Props) {
  const [editing, setEditing] = useState(false)
  const [pick, setPick] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const options = question.options ?? []
  const timeline = question.review_frames ?? []
  const [browse, setBrowse] = useState(!options.length)
  const cursor = Math.max(0, timeline.indexOf(pick ?? options[0] ?? ''))
  const active = browse ? timeline[cursor] : pick
  const time = (id: string) => secs(Number(id.slice(1)))

  async function save(value: string) {
    setBusy(true)
    setError('')
    try {
      await api.answer(jobId, question.id, value === 'none' ? 'family_corrected' : 'family_confirmed', value)
      await onSaved()
      setPick(null)
      setEditing(false)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  if (answer && !editing) {
    const chosen = answer.value && (options.includes(answer.value) || timeline.includes(answer.value)) ? answer.value : null
    return (
      <div className={`moment-result status ${chosen ? 'ok' : 'needs_confirmation'}`} role="status">
        <span>{chosen ? `Family chose the frame at ${time(chosen)}` : 'No matching moment. The original audio is still available.'}</span>
        <button className="link" onClick={() => { setPick(chosen); setBrowse(!options.length || (!!chosen && !options.includes(chosen))); setEditing(true) }}>Change choice</button>
      </div>
    )
  }

  return (
    <section className="moment-picker" aria-label="Choose a moment">
      <strong>Which moment did she mean?</strong>
      {options.length > 0 && <p className="fine">Tap a frame to inspect it before saving.</p>}
      <div className="moments">
        {options.map((id, i) => (
          <button key={id} className="moment" aria-pressed={active === id} disabled={busy} onClick={() => { setBrowse(false); setPick(id) }}>
            <img src={api.frame(jobId, id)} alt={`Moment ${i + 1}`} />
            <span>{time(id)}</span>
          </button>
        ))}
      </div>
      {timeline.length > 0 && !browse && (
        <button className="link browse" disabled={busy} onClick={() => setBrowse(true)}>Find another frame</button>
      )}
      {active && <img className="moment-preview" src={api.frame(jobId, active)} alt={`Selected frame at ${time(active)}`} />}
      {browse && active && (
        <div className="film-search">
          <label>Video frames · {time(active)}
            <input type="range" min="0" max={timeline.length - 1} value={cursor}
              aria-valuetext={time(active)} onChange={e => setPick(timeline[Number(e.target.value)])} disabled={busy} />
          </label>
          <button disabled={busy || cursor === 0} onClick={() => setPick(timeline[cursor - 1])} aria-label="Previous frame">←</button>
          <button disabled={busy || cursor === timeline.length - 1} onClick={() => setPick(timeline[cursor + 1])} aria-label="Next frame">→</button>
        </div>
      )}
      <div className="moment-actions">
        {active && <button disabled={busy} className="primary" onClick={() => save(active)}>Use this moment</button>}
        {question.kind === 'choose' && <button disabled={busy} className="link" onClick={() => save('none')}>None of these</button>}
        {editing && <button disabled={busy} className="link" onClick={() => { setEditing(false); setError('') }}>Cancel</button>}
      </div>
      {error && <p role="alert" className="error">{error}</p>}
    </section>
  )
}
