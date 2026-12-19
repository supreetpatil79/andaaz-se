import { useRef, useState, type ReactNode } from 'react'
import { api, secs } from './api'
import { comparison, difference, type Still } from './comparison'
import type { Evidence } from './types'

type Props = {
  evidence: Evidence
  jobId: string
  playing?: 'hear' | 'see'
  stop: () => void
  children: ReactNode
}

export function CuePair({ evidence, jobId, playing, stop, children }: Props) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [index, setIndex] = useState(0)
  const views = comparison(evidence)
  if (!views) return children
  const { cue, pair, frames, gap, boundary, family } = views
  const current = frames[index] ?? cue
  const timing = difference(gap)
  const inspect = (f: Still) => {
    stop()
    setIndex(frames.findIndex(x => x.id === f.id))
    dialog.current?.showModal()
  }
  const source = (f: Still) => api.frame(jobId, f.id)
  const caption = (f: Still) => f.label + ' · ' + secs(f.ms)
  const next = (delta: number) => setIndex(i => (i + delta + frames.length) % frames.length)

  return (
    <section className="cue-pair" aria-label="Compare the cooking moment">
      <div className="cue-title">
        <h3>{gap === null ? cue.label : 'Why this moment?'}</h3>
        {timing && <strong className="cue-gap">{timing}</strong>}
      </div>
      <div className={'cue-stills' + (pair.length === 1 ? ' single' : '')}>
        {pair.map(f => (
          <button key={f.id} className={'cue-view' + (f === cue ? ' selected' : '')}
            onClick={() => inspect(f)} aria-label={'Enlarge ' + caption(f)} aria-haspopup="dialog">
            <img src={source(f)} alt="" />
            <span className="expand-mark" aria-hidden="true">⤢</span>
          </button>
        ))}
        <div className={'cue-playback ' + (playing ?? 'idle')}>{children}</div>
      </div>
      <div className="cue-captions">
        {pair.map(f => (
          <div key={f.id} className={f === cue ? 'selected' : ''}>
            <strong>{f.label}</strong>
            <span>{(playing === 'hear' && f === pair[0]) ? 'Playing voice' :
              (playing === 'see' && f === cue) ? 'Looping clip' : secs(f.ms)}</span>
          </div>
        ))}
      </div>
      {evidence.visual?.cue && <p className="cue-description">{evidence.visual.cue}</p>}
      {boundary && (
        <button className="addition-view" onClick={() => inspect(boundary)} aria-haspopup="dialog">
          <img src={source(boundary)} alt="" />
          <span><strong>{boundary.label}</strong> · {secs(boundary.ms)}<small>First seen {secs(boundary.ms - cue.ms)} after the {family ? 'family pick' : 'cue'}</small></span>
          <span aria-hidden="true">⤢</span>
        </button>
      )}
      <dialog ref={dialog} className="cue-dialog" aria-label="Inspect video frames"
        onKeyDown={event => {
          if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
            event.preventDefault()
            event.stopPropagation()
            next(event.key === 'ArrowLeft' ? -1 : 1)
          }
        }}>
        <header>
          <strong aria-live="polite">{caption(current)}</strong>
          <button className="chip" onClick={() => dialog.current?.close()}>Close</button>
        </header>
        <img src={source(current)} alt={current.label} />
        {frames.length > 1 && <div className="cue-nav">
          {frames.map((f, i) => <button key={f.id} aria-pressed={current === f}
            onClick={() => setIndex(i)}>{f.label}</button>)}
        </div>}
      </dialog>
    </section>
  )
}
