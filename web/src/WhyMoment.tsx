import { useEffect, useRef, useState } from 'react'
import { api, fmt, secs } from './api'
import type { Evidence, Interval, Step } from './types'

const frameMs = (id: string) => Number(id.slice(1))
const clean = (w: string) => w.replace(/[.,।!?]/g, '')

type Side = {
  frame: string | null
  label: string
  note: string
  clip: Interval | null
  kind: 'voice' | 'action'
  tone: 'said' | 'linked' | 'family' | 'guess' | 'none'
}

/** The frame at her words beside the frame she meant, each with its own playback, and the gap between them. */
export function WhyMoment({ jobId, step, evidence }: { jobId: string; step: Step; evidence: Evidence }) {
  const [zoom, setZoom] = useState(false)
  const said = evidence.speech
  const word = said?.ref_word ? clean(said.ref_word) : null
  const naive = evidence.same_time_frame_id
  const family = evidence.confirmation.status !== 'none' && !!evidence.visual
  const guess = !evidence.visual && evidence.level === 'suggested' ? evidence.candidates?.[0] ?? null : null
  const meant = evidence.visual?.best_frame_id ?? guess?.best_frame_id ?? null
  const actionClip = step.clips.see_ms ?? (guess ? ([Math.max(0, guess.interval_ms[0] - 500), guess.interval_ms[1] + 1500] as Interval) : null)

  const left: Side = {
    frame: naive,
    label: word ? `When she said “${word}”` : 'When she said it',
    note: said ? `${secs(said.ref_ms?.[0] ?? said.interval_ms[0])} · what matching the timestamp shows` : 'No speech',
    clip: step.clips.hear_ms,
    kind: 'voice',
    tone: 'said',
  }
  const right: Side = {
    frame: meant,
    label: 'What she meant',
    note: meant
      ? `${secs(frameMs(meant))} · ${family ? 'picked by the family' : evidence.visual ? 'linked from the video' : 'best guess, not confirmed'}`
      : 'Not clearly seen; ask in Puchho Dadi Se',
    clip: actionClip,
    kind: 'action',
    tone: family ? 'family' : evidence.visual ? 'linked' : guess ? 'guess' : 'none',
  }

  const ref = said?.ref_ms?.[0] ?? said?.interval_ms[0] ?? null
  const gap = meant !== null && ref !== null ? frameMs(meant) - ref : null
  const gapText = gap === null ? null
    : Math.abs(gap) < 500 ? `Shown at the same moment as ${word ? `“${word}”` : 'her words'}`
    : `Shown ${(Math.abs(gap) / 1000).toFixed(1)} s ${gap < 0 ? 'before' : 'after'} ${word ? `“${word}”` : 'her words'}`

  return (
    <section className="moment" aria-label="Why this moment?">
      <header>
        <h3>Why this moment?</h3>
        {gapText ? <p className={`gap ${right.tone}`}>{gapText}</p> : null}
      </header>
      <div className="moment-pair">
        <Pane key={`${step.index}-said`} jobId={jobId} side={left} onZoom={() => setZoom(true)} />
        <Pane key={`${step.index}-meant`} jobId={jobId} side={right} onZoom={() => setZoom(true)} />
      </div>
      {zoom ? <Zoom jobId={jobId} sides={[left, right]} gapText={gapText} onClose={() => setZoom(false)} /> : null}
    </section>
  )
}

function Pane({ jobId, side, onZoom }: { jobId: string; side: Side; onZoom: () => void }) {
  const video = useRef<HTMLVideoElement>(null)
  const [playing, setPlaying] = useState(false)
  const clipStart = side.clip?.[0]
  const clipEnd = side.clip?.[1]

  useEffect(() => {
    const v = video.current
    if (v && side.frame) {
      const at = frameMs(side.frame) / 1000
      const seek = () => { v.currentTime = at }
      if (v.readyState >= 1) seek()
      else v.addEventListener('loadedmetadata', seek, { once: true })
    }
  }, [side.frame, clipStart, clipEnd])

  useEffect(() => {
    const v = video.current
    if (!v || !playing || !side.clip) return
    const [start, end] = side.clip
    v.muted = side.kind === 'action'
    v.currentTime = start / 1000
    void v.play().catch(() => setPlaying(false))
    let raf = 0
    const tick = () => {
      if (v.currentTime * 1000 >= end) {
        if (side.kind === 'action') v.currentTime = start / 1000
        else { v.pause(); setPlaying(false); return }
      }
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => { cancelAnimationFrame(raf); v.pause() }
  }, [playing, side.clip, side.kind])

  return (
    <figure className={`pane ${side.tone}`}>
      {side.frame ? (
        <button className="pane-media" onClick={onZoom} aria-label={`Enlarge: ${side.label}`}>
          <video ref={video} src={api.video(jobId)} playsInline preload="metadata" muted={side.kind === 'action'}
            poster={api.frame(jobId, side.frame)} />
        </button>
      ) : <div className="noframe">{side.note}</div>}
      <figcaption>
        <strong>{side.label}</strong>
        {side.frame ? <span>{side.note}</span> : null}
      </figcaption>
      {side.clip ? (
        <button className={`chip ${side.kind === 'voice' ? 'ghost' : ''} ${playing ? 'on' : ''}`} onClick={() => setPlaying((p) => !p)}>
          {playing ? 'Stop' : side.kind === 'voice' ? 'Play her voice' : 'Play the action'} · {fmt(side.clip[0])}
        </button>
      ) : null}
    </figure>
  )
}

function Zoom({ jobId, sides, gapText, onClose }: { jobId: string; sides: Side[]; gapText: string | null; onClose: () => void }) {
  const box = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const d = box.current
    if (d && !d.open) d.showModal()  // unmounting removes the dialog; closing here would fire onClose
  }, [])
  return (
    <dialog ref={box} className="zoom" onClose={onClose} onClick={(e) => { if (e.target === box.current) onClose() }}>
      <div className="zoom-pair">
        {sides.map((s) => (
          <figure key={s.kind} className={`pane ${s.tone}`}>
            {s.frame ? <img src={api.frame(jobId, s.frame)} alt={`${s.label}, ${s.note}`} /> : <div className="noframe">{s.note}</div>}
            <figcaption><strong>{s.label}</strong>{s.frame ? <span>{s.note}</span> : null}</figcaption>
          </figure>
        ))}
      </div>
      {gapText ? <p className="gap">{gapText}</p> : null}
      <button className="primary" onClick={onClose} autoFocus>Close</button>
    </dialog>
  )
}
