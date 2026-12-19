import type { Evidence } from './types'

export type Still = { id: string; label: string; ms: number }

// The selected still may be several seconds into its replay interval. Only compare
// sampled images here. The clip-start offset stays available in the technical details.
function still(id: string | null, label: string): Still | null {
  return id && /^f\d{6}$/.test(id) ? { id, label, ms: Number(id.slice(1)) } : null
}

export function comparison(e: Evidence) {
  if (!e.visual) return null
  const family = e.confirmation.status === 'family_confirmed' && e.confirmation.value === e.visual.best_frame_id
  const cue = still(e.visual.best_frame_id, family ? 'Family pick' : 'Cooking cue')
  if (!cue) return null
  const words = e.speech ? still(e.same_time_frame_id, 'Near her words') : null
  const gap = words ? cue.ms - words.ms : null
  const addition = e.boundary ? still(e.boundary.frame_id, e.boundary.action) : null
  const boundary = addition && addition.ms > cue.ms ? addition : null
  const pair = words && gap !== 0 ? [words, cue] : [cue]
  const frames = boundary && boundary.id !== words?.id ? [...pair, boundary] : pair
  return { cue, pair, frames, gap, boundary, family }
}

export function difference(gap: number | null) {
  if (gap === null) return null
  if (gap === 0) return 'Same frame'
  const amount = Math.abs(gap)
  return (amount < 100 ? amount + ' ms' : (amount / 1000).toFixed(1) + ' s') + (gap < 0 ? ' earlier' : ' later')
}
