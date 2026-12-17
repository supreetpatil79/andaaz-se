// Mirrors api/schema.py (snake_case as served).
export type Interval = [number, number]
export type Quantity = { text: string | null; value: number | null; unit: string | null; grams: number | null; source: 'spoken' | 'family' | 'unknown'; derivation: string | null }
export type Evidence = {
  id: string
  speech: { quote: string; meaning: string | null; word_ids: string[]; interval_ms: Interval } | null
  visual: { frame_ids: string[]; interval_ms: Interval; best_frame_id: string; cue: string | null } | null
  offset_ms: number | null
  quantity: Quantity
  score: { total: number; semantic: number; visibility: number; sequence: number; proximity: number; margin: number } | null
  uncertainty: string[]
  conflicts: { kind: string; speech: string; vision: string }[]
  confirmation: { status: 'none' | 'family_confirmed' | 'family_corrected'; value: string | null; at: string | null }
  reason: string
}
export type Step = { index: number; action: string; evidence_id: string; status: 'linked' | 'speech_only' | 'needs_confirmation' | 'conflict'; reason: string; clips: { see_ms: Interval | null; hear_ms: Interval | null } }
export type Question = { id: string; evidence_id: string; kind: 'cue' | 'quantity' | 'conflict'; text_en: string; text_hi: string; frame_id: string | null; clip_ms: Interval | null }
export type Ingredient = { name: string; quantity: Quantity; evidence_ids: string[] }
export type Recipe = { job_id: string; title: string | null; duration_ms: number; steps: Step[]; evidence: Evidence[]; ingredients: Ingredient[]; questions: Question[]; provenance: { est_cost_usd: number; calls: unknown[]; models: Record<string, string> } }
export type Job = { id: string; state: 'queued' | 'running' | 'done' | 'failed' | 'interrupted'; stage: string | null; milestone: string | null; error: string | null; recipe?: Recipe }
