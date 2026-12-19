import type { Job } from './types'

const BASE = '/api'

async function ok<T>(r: Response): Promise<T> {
  if (!r.ok) {
    const body = await r.json().catch(() => ({}))
    throw new Error(body.detail ?? `Request failed (${r.status})`)
  }
  return r.json()
}

export const api = {
  upload: (file: File) => {
    const f = new FormData()
    f.append('video', file)
    f.append('language', 'hi')
    return fetch(`${BASE}/jobs`, { method: 'POST', body: f }).then(ok<{ id: string }>)
  },
  sample: () => fetch(`${BASE}/sample`).then((r) => (r.ok ? r.json() as Promise<{ id: string }> : null)).catch(() => null),
  job: (id: string, signal?: AbortSignal) => fetch(`${BASE}/jobs/${id}`, { signal }).then(ok<Job>),
  retry: (id: string) => fetch(`${BASE}/jobs/${id}/retry`, { method: 'POST' }).then(ok<Job>),
  answer: (id: string, question_id: string, status: 'family_confirmed' | 'family_corrected', value?: string) =>
    fetch(`${BASE}/jobs/${id}/answers`, {
      method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ question_id, status, value }),
    }).then(ok),
  remove: (id: string) => fetch(`${BASE}/jobs/${id}`, { method: 'DELETE' }),
  video: (id: string) => `${BASE}/jobs/${id}/video`,
  frame: (id: string, frame: string) => `${BASE}/jobs/${id}/frames/${frame}`,
}

export const secs = (ms: number) => `${(ms / 1000).toFixed(1)} s`

export const fmt = (ms: number) => {
  const s = Math.max(0, Math.round(ms / 1000))
  return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`
}
