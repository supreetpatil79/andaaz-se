// Mirrors api/schema.py (snake_case as served).
export type Interval = [number, number]
export type Quantity = { text: string | null; value: number | null; unit: string | null; grams: number | null; source: 'spoken' | 'family' | 'unknown'; derivation: string | null }
export type Evidence = {
  boundary?: { frame_id: string; ms: number; action: string } | null
  id: string
  speech: { quote: string; meaning: string | null; word_ids: string[]; interval_ms: Interval; ref_word: string | null; ref_ms: Interval | null } | null
  visual: { frame_ids: string[]; interval_ms: Interval; best_frame_id: string; cue: string | null } | null
  same_time_frame_id: string | null
  offset_ms: number | null
  quantity: Quantity
  score: { total: number; semantic: number; visibility: number; sequence: number; proximity: number; margin: number } | null
  uncertainty: string[]
  conflicts: { kind: string; speech: string; vision: string }[]
  confirmation: { status: 'none' | 'family_confirmed' | 'family_corrected'; value: string | null; at: string | null }
  reason: string
  // engine v2 (absent on 0.x recipes)
  level?: Level | null
  level_before_verify?: Level | null
  candidates?: Candidate[]
  verification?: { model: string; choice: number | null; frame_ids: string[]; reason: string; cached: boolean } | null
  claim?: 'ingredient' | 'action' | null
}
export type Level = 'verified' | 'suggested' | 'unresolved'
export type Channel = { name: string; weight: number; value: number | null; penalty: number; note: string }
export type Candidate = { frame_ids: string[]; interval_ms: Interval; best_frame_id: string; shot: number | null; support: number; coverage: number; total: number; channels: Channel[]; search: string }
export type Step = { index: number; action: string; subject: string | null; evidence_id: string; status: 'linked' | 'suggested' | 'speech_only' | 'needs_confirmation' | 'conflict'; reason: string; clips: { see_ms: Interval | null; hear_ms: Interval | null } }
export type Question = { id: string; evidence_id: string; subject: string | null; kind: 'cue' | 'quantity' | 'conflict' | 'choose' | 'omission'; options?: string[]; review_frames?: string[]; text_en: string; text_hi: string; frame_id: string | null; clip_ms: Interval | null }
export type Ingredient = { name: string; quantity: Quantity; evidence_ids: string[] }
export type Recipe = { job_id: string; title: string | null; duration_ms: number; steps: Step[]; evidence: Evidence[]; ingredients: Ingredient[]; questions: Question[]; provenance: { pipeline_version: string; est_cost_usd: number; calls: { provider: string; stage: string; model: string; cached: boolean }[]; models: Record<string, string>; latency_ms: number; stages: { name: string; ms: number; cached: boolean }[] }; notes: string[] }
export type Answer = { status: 'family_confirmed' | 'family_corrected'; value: string | null; at: string }
export type Job = { answers?: Record<string, Answer>; id: string; state: 'queued' | 'running' | 'done' | 'failed' | 'interrupted'; stage: string | null; milestone: string | null; error: string | null; recipe?: Recipe }
