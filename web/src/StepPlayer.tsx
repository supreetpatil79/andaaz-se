import { useEffect, useRef, useState } from 'react'
import { api, fmt } from './api'
import type { Evidence, Interval, Step } from './types'

type Mode = { kind: 'see' | 'hear'; range: Interval } | null

const SEE_LABEL: Record<string, string> = { carrot: 'See the carrots', ghee: 'See the ghee', milk: 'See the milk' }

/** One video element; "see" loops a silent visual interval, "hear" plays the spoken interval once. */
export function StepPlayer({ jobId, step, evidence, ingredient }: { jobId: string; step: Step; evidence: Evidence; ingredient: string | null }) {
  const video = useRef<HTMLVideoElement>(null)
  const [mode, setMode] = useState<Mode>(null)

  // Show the step's own moment before anything is pressed; cancel any playback on step change.
  useEffect(() => {
    setMode(null)
    const v = video.current
    const at = (step.clips.see_ms?.[0] ?? step.clips.hear_ms?.[0] ?? 0) / 1000
    if (v) {
      const seek = () => { v.currentTime = at }
      if (v.readyState >= 1) seek()
      else v.addEventListener('loadedmetadata', seek, { once: true })
    }
    return () => { v?.pause() }
  }, [step.index, step.clips.see_ms, step.clips.hear_ms])

  useEffect(() => {
    const v = video.current
    if (!v || !mode) return
    let raf = 0
    const [start, end] = mode.range
    v.muted = mode.kind === 'see'
    v.currentTime = start / 1000
    void v.play().catch(() => setMode(null))
    const tick = () => {
      if (v.currentTime * 1000 >= end) {
        if (mode.kind === 'see') v.currentTime = start / 1000
        else { v.pause(); setMode(null); return }
      }
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => { cancelAnimationFrame(raf); v.pause() }
  }, [mode])

  const see = step.clips.see_ms
  const hear = step.clips.hear_ms
  const toggle = (kind: 'see' | 'hear', range: Interval) =>
    setMode((m) => (m?.kind === kind ? null : { kind, range }))

  return (
    <div className="player">
      <video ref={video} src={api.video(jobId)} playsInline preload="auto"
        poster={evidence.visual ? api.frame(jobId, evidence.visual.best_frame_id) : undefined} />
      <div className="player-actions">
        {see ? (
          <button className={`chip ${mode?.kind === 'see' ? 'on' : ''}`} onClick={() => toggle('see', see)}>
            {mode?.kind === 'see' ? 'Stop' : (SEE_LABEL[ingredient ?? ''] ?? 'See what she meant')} · {fmt(see[0])}
          </button>
        ) : null}
        {hear ? (
          <button className={`chip ghost ${mode?.kind === 'hear' ? 'on' : ''}`} onClick={() => toggle('hear', hear)}>
            {mode?.kind === 'hear' ? 'Stop' : 'Hear Dadi'} · {fmt(evidence.speech?.interval_ms[0] ?? hear[0])}
          </button>
        ) : null}
      </div>
    </div>
  )
}
