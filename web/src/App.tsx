import { useEffect, useMemo, useRef, useState } from 'react'
import { api, fmt } from './api'
import { StepPlayer } from './StepPlayer'
import type { Evidence, Job, Question, Recipe } from './types'

const MILESTONES = [
  { stage: 'probe', en: 'Checking the video', hi: 'वीडियो देख रहे हैं' },
  { stage: 'speech', en: 'Finding her words', hi: 'उनकी बातें सुन रहे हैं' },
  { stage: 'vision', en: 'Checking the gestures', hi: 'हाथ और कड़ाही देख रहे हैं' },
  { stage: 'align', en: 'Linking the steps', hi: 'बात और पल जोड़ रहे हैं' },
]

const ING_HI: Record<string, string> = { carrot: 'गाजर', milk: 'दूध', ghee: 'घी', sugar: 'चीनी', cardamom: 'इलायची', nuts: 'मेवे', khoya: 'खोया' }

export default function App() {
  const [jobId, setJobId] = useState<string | null>(() => new URLSearchParams(location.search).get('job'))
  const [job, setJob] = useState<Job | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const url = new URL(location.href)
    if (jobId) url.searchParams.set('job', jobId)
    else url.searchParams.delete('job')
    history.replaceState(null, '', url)
  }, [jobId])

  useEffect(() => {
    if (!jobId) return
    const ctl = new AbortController()
    let timer = 0
    const poll = async () => {
      try {
        const j = await api.job(jobId, ctl.signal)
        setJob(j)
        if (j.state === 'queued' || j.state === 'running') timer = window.setTimeout(poll, 1500)
      } catch (e) {
        if (!ctl.signal.aborted) setError((e as Error).message)
      }
    }
    void poll()
    return () => { ctl.abort(); clearTimeout(timer) }
  }, [jobId, job?.state === 'queued'])

  const reset = () => { setJobId(null); setJob(null); setError(null) }

  if (!jobId) return <Choose onJob={setJobId} error={error} setError={setError} />
  if (job?.state === 'done' && job.recipe) return <CookAlong recipe={job.recipe} onBack={reset} onChange={() => api.job(jobId).then(setJob)} />
  return <Process job={job} error={error} onBack={reset} onRetry={() => api.retry(jobId).then(() => setJob((j) => j && { ...j, state: 'queued', error: null }))} />
}

function Choose({ onJob, error, setError }: { onJob: (id: string) => void; error: string | null; setError: (e: string | null) => void }) {
  const input = useRef<HTMLInputElement>(null)
  const [busy, setBusy] = useState(false)
  const pick = async (file: File | undefined) => {
    if (!file) return
    setError(null)
    if (file.size > 60 * 1024 * 1024) return setError('The video is larger than 60 MB.')
    setBusy(true)
    try { onJob((await api.upload(file)).id) } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <main className="choose">
      <header className="hero">
        <p className="eyebrow" lang="hi">अंदाज़ से · Andaaz Se</p>
        <h1>What did Dadi mean by <em>“this much”</em>?</h1>
        <p className="lede">Upload a short video of someone in your family cooking. We link her words to the moment she meant, so the recipe keeps her way of doing it.</p>
      </header>
      <section className="card">
        <button className="primary" disabled={busy} onClick={() => input.current?.click()}>
          {busy ? 'Uploading…' : 'Choose MP4'}
        </button>
        <input ref={input} type="file" accept="video/mp4,video/quicktime" hidden onChange={(e) => pick(e.target.files?.[0])} />
        <p className="fine">Up to 90 seconds, 60 MB, with sound.</p>
        {error ? <p className="error" role="alert">{error}</p> : null}
        <details className="disclosure">
          <summary>What happens to the video</summary>
          <p>The video stays on this computer. Short audio pieces and still frames are sent to Amazon Bedrock (US East) to read speech and describe what is visible. Nothing is published. You can delete the job and its files at any time.</p>
        </details>
      </section>
    </main>
  )
}

function Process({ job, error, onBack, onRetry }: { job: Job | null; error: string | null; onBack: () => void; onRetry: () => void }) {
  const current = MILESTONES.findIndex((m) => m.stage === job?.stage)
  const failed = job?.state === 'failed' || job?.state === 'interrupted'
  return (
    <main className="process">
      <button className="link" onClick={onBack}>← Choose another video</button>
      <h2>{failed ? 'That did not work' : 'Listening and watching'}</h2>
      <ol className="milestones" aria-live="polite">
        {MILESTONES.map((m, i) => (
          <li key={m.stage} className={i < current ? 'done' : i === current ? (failed ? 'failed' : 'now') : ''}>
            <span className="dot" aria-hidden />
            <span><strong>{m.en}</strong><span className="hi" lang="hi">{m.hi}</span></span>
          </li>
        ))}
      </ol>
      {failed ? (
        <div className="card">
          <p className="error" role="alert">{job?.error ?? 'The job stopped before it finished.'}</p>
          <button className="primary" onClick={onRetry}>Try again</button>
        </div>
      ) : null}
      {error ? <p className="error" role="alert">{error}</p> : null}
    </main>
  )
}

function CookAlong({ recipe, onBack, onChange }: { recipe: Recipe; onBack: () => void; onChange: () => void }) {
  const [i, setI] = useState(0)
  const [tab, setTab] = useState<'steps' | 'dadi'>('steps')
  const ev = useMemo(() => Object.fromEntries(recipe.evidence.map((e) => [e.id, e])), [recipe])
  const step = recipe.steps[i]
  const evidence = step ? ev[step.evidence_id] : null
  const ingredient = recipe.ingredients.find((g) => g.evidence_ids.includes(step?.evidence_id ?? ''))?.name ?? null
  const open = recipe.questions.filter((q) => ev[q.evidence_id]?.confirmation.status === 'none')

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).tagName === 'INPUT') return
      if (e.key === 'ArrowRight') setI((n) => Math.min(recipe.steps.length - 1, n + 1))
      if (e.key === 'ArrowLeft') setI((n) => Math.max(0, n - 1))
    }
    addEventListener('keydown', onKey)
    return () => removeEventListener('keydown', onKey)
  }, [recipe.steps.length])

  return (
    <main className="cook">
      <header className="cook-head">
        <button className="link" onClick={onBack}>← New video</button>
        <nav className="tabs" role="tablist">
          <button role="tab" aria-selected={tab === 'steps'} onClick={() => setTab('steps')}>Cook along</button>
          <button role="tab" aria-selected={tab === 'dadi'} onClick={() => setTab('dadi')}>
            Puchho Dadi Se {open.length ? <span className="badge">{open.length}</span> : null}
          </button>
        </nav>
      </header>

      <div className="cook-body">
        {tab === 'steps' && step && evidence ? (
          <section className="step">
            <p className="count">Step {step.index} of {recipe.steps.length}</p>
            <h2>{step.action}</h2>
            {evidence.speech ? <blockquote lang="hi">“{evidence.speech.quote}”</blockquote> : null}
            <StepPlayer jobId={recipe.job_id} step={step} evidence={evidence} ingredient={ingredient} />
            <Status evidence={evidence} status={step.status} reason={step.reason} />
            <Why evidence={evidence} />
            <div className="pager">
              <button disabled={i === 0} onClick={() => setI(i - 1)}>Back</button>
              <button className="primary" disabled={i === recipe.steps.length - 1} onClick={() => setI(i + 1)}>Next step</button>
            </div>
          </section>
        ) : null}
        {tab === 'steps' && !step ? <p className="card">We could not find any cooking steps in what was said.</p> : null}

        {tab === 'dadi' ? (
          <section className="dadi">
            <h2>Questions for the family</h2>
            <p className="lede">Ask the cook. Her answer updates the recipe; the original video and words stay as they were.</p>
            {recipe.questions.length === 0 ? <p className="card">Nothing to ask. Every step was clear.</p> : null}
            {recipe.questions.map((q) => <Ask key={q.id} q={q} jobId={recipe.job_id} evidence={ev[q.evidence_id]} onDone={onChange} />)}
          </section>
        ) : null}

        <aside className="ingredients">
          <h3>Ingredients</h3>
          <ul>
            {recipe.ingredients.map((g) => (
              <li key={g.name}>
                <span>{g.name} <span className="hi" lang="hi">{ING_HI[g.name] ?? ''}</span></span>
                <span className={`qty ${g.quantity.source}`}>
                  {g.quantity.source === 'unknown' ? 'amount unknown' : g.quantity.text}
                  {g.quantity.grams ? ` ≈ ${g.quantity.grams} g` : ''}
                  {g.quantity.source === 'family' ? ' · family confirmed' : ''}
                </span>
              </li>
            ))}
          </ul>
        </aside>
      </div>
    </main>
  )
}

function Status({ evidence, status, reason }: { evidence: Evidence; status: string; reason: string }) {
  if (evidence.confirmation.status !== 'none')
    return <p className="status ok">Family confirmed{evidence.confirmation.value ? `: ${evidence.confirmation.value}` : ''}</p>
  if (status === 'linked') return null
  const text = status === 'conflict'
    ? `Her words and the video disagree: she seemed to say ${evidence.conflicts[0]?.speech}, but we see ${evidence.conflicts[0]?.vision}.`
    : status === 'speech_only' ? 'Said, but not clearly seen.' : reason
  return <p className={`status ${status}`}>{text} Ask the cook to confirm.</p>
}

function Why({ evidence }: { evidence: Evidence }) {
  if (!evidence.visual || !evidence.speech) return null
  const off = evidence.offset_ms ?? 0
  return (
    <details className="why">
      <summary>Why this frame?</summary>
      <dl>
        <dt>She said it</dt><dd>{fmt(evidence.speech.interval_ms[0])}</dd>
        <dt>We see it</dt><dd>{fmt(evidence.visual.interval_ms[0])}–{fmt(evidence.visual.interval_ms[1])}</dd>
        <dt>Gap</dt><dd>{Math.abs(off / 1000).toFixed(1)} s {off < 0 ? 'before her words' : 'after her words'}</dd>
        {evidence.visual.cue ? <><dt>Visible</dt><dd>{evidence.visual.cue}</dd></> : null}
      </dl>
      <p className="fine">{evidence.reason}</p>
      {evidence.score ? <p className="fine">Match score {evidence.score.total.toFixed(2)} (a heuristic, not a probability); next different moment {evidence.score.margin.toFixed(2)} lower.</p> : null}
    </details>
  )
}

function Ask({ q, jobId, evidence, onDone }: { q: Question; jobId: string; evidence: Evidence; onDone: () => void }) {
  const [value, setValue] = useState('')
  const [busy, setBusy] = useState(false)
  const done = evidence.confirmation.status !== 'none'
  const send = async (status: 'family_confirmed' | 'family_corrected') => {
    setBusy(true)
    try { await api.confirm(jobId, q.evidence_id, status, value || undefined); onDone() } finally { setBusy(false) }
  }
  return (
    <article className={`ask ${done ? 'answered' : ''}`}>
      {q.frame_id ? <img src={api.frame(jobId, q.frame_id)} alt="The moment in question" /> : <div className="noframe">No clear frame</div>}
      <div>
        <p className="q" lang="hi">{q.text_hi}</p>
        <p className="q-en">{q.text_en}</p>
        {done ? <p className="status ok">Family confirmed{evidence.confirmation.value ? `: ${evidence.confirmation.value}` : ''}</p> : (
          <>
            {q.kind === 'cue' && q.frame_id ? <button className="chip" disabled={busy} onClick={() => send('family_confirmed')}>Yes, this moment</button> : null}
            <label className="answer">
              <span>{q.kind === 'quantity' ? 'Her amount (e.g. 2 chammach)' : 'Her answer'}</span>
              <input value={value} maxLength={120} onChange={(e) => setValue(e.target.value)} />
            </label>
            <button className="primary" disabled={busy || !value.trim()} onClick={() => send('family_corrected')}>Save her answer</button>
          </>
        )}
      </div>
    </article>
  )
}
