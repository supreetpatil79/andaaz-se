import type React from 'react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { MomentPicker } from './MomentPicker'
import { api } from './api'
import { ProcessingDetails } from './ProcessingDetails'
import { RecipeCard } from './RecipeCard'
import { StepPlayer } from './StepPlayer'
import { WhyStep } from './WhyStep'
import type { Answer, Evidence, Job, Question, Recipe } from './types'

const MILESTONES = [
  { stage: 'probe', en: 'Checking the video', hi: 'वीडियो देख रहे हैं' },
  { stage: 'speech', en: 'Finding her words', hi: 'उनकी बातें सुन रहे हैं' },
  { stage: 'vision', en: 'Checking the gestures', hi: 'हाथ और कड़ाही देख रहे हैं' },
  { stage: 'align', en: 'Linking the steps', hi: 'बात और पल जोड़ रहे हैं' },
]

const JOB_ID = /^[a-f0-9]{32}$/

const PLACEHOLDER: Record<string, string> = {
  quantity: 'e.g. 2 chammach, 1 katori, 500 g',
  omission: 'e.g. yes, 1 cup — or no, it was not added',
  conflict: 'e.g. it was milk, not water',
  cue: 'e.g. until it turns darker and the ghee separates',
}

function Missing({ onBack }: { onBack: () => void }) {
  return (
    <main className="process">
      <h2>We couldn't find that recipe</h2>
      <p className="lede">The link may be wrong, or the video was deleted.</p>
      <button className="primary" onClick={onBack}>Choose a video</button>
    </main>
  )
}

const ING_HI: Record<string, string> = { carrot: 'गाजर', milk: 'दूध', ghee: 'घी', sugar: 'चीनी', cardamom: 'इलायची', nuts: 'मेवे', khoya: 'खोया' }

export default function App() {
  const fromUrl = () => new URLSearchParams(location.search).get('job')
  const [jobId, setJobIdState] = useState<string | null>(fromUrl)
  const [retryCount, setRetryCount] = useState(0)
  const [job, setJob] = useState<Job | null>(null)
  const [error, setError] = useState<string | null>(null)

  // Each job is its own history entry, so browser Back returns to it.
  const setJobId = (id: string | null) => {
    const url = new URL(location.href)
    if (id) url.searchParams.set('job', id)
    else url.searchParams.delete('job')
    if (url.href !== location.href) history.pushState(null, '', url)
    setJob(null)
    setError(null)
    setJobIdState(id)
  }
  useEffect(() => {
    const onPop = () => { setJob(null); setError(null); setJobIdState(fromUrl()) }
    addEventListener('popstate', onPop)
    return () => removeEventListener('popstate', onPop)
  }, [])

  useEffect(() => {
    if (!jobId || !JOB_ID.test(jobId)) return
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
  }, [jobId, retryCount])

  const reset = () => setJobId(null)

  if (jobId && (!JOB_ID.test(jobId) || error === 'No such job.')) return <Missing onBack={reset} />
  if (!jobId) return <Choose onJob={setJobId} error={error} setError={setError} />
  if (job?.state === 'done' && job.recipe) return <CookAlong recipe={job.recipe} answers={job.answers ?? {}} onBack={reset} onChange={async () => {
    const updated = await api.job(jobId)
    if (fromUrl() === jobId) setJob(updated)
  }} />
  const retry = async () => {
    setError(null)
    try {
      await api.retry(jobId)
      if (fromUrl() !== jobId) return
      setJob((j) => j && { ...j, state: 'queued', error: null })
      setRetryCount(n => n + 1)
    } catch (err) {
      if (fromUrl() === jobId) setError((err as Error).message)
    }
  }
  return <Process job={job} error={error} onBack={reset} onRetry={retry} />
}

function Choose({ onJob, error, setError }: { onJob: (id: string) => void; error: string | null; setError: (e: string | null) => void }) {
  const input = useRef<HTMLInputElement>(null)
  const [busy, setBusy] = useState(false)
  const [over, setOver] = useState(false)
  const [sample, setSample] = useState<string | null>(null)
  useEffect(() => { void api.sample().then((r) => setSample(r?.id ?? null)) }, [])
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
        <p className="lede">Keep her voice, the flick of her spoon and the colour of the carrots just before the milk goes in. Turn a family cooking video into a recipe you can follow.</p>
      </header>
      <section className={`card drop ${over ? 'over' : ''}`}
        onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); if (!busy) void pick(e.dataTransfer.files[0]) }}>
        <p className="eyebrow">01 / Your kitchen</p>
        <h2>Start with a video</h2>
        <p>Choose a short clip with the cook speaking in Hindi. Keep the pan and hands in view.</p>
        <button className="primary" disabled={busy} onClick={() => input.current?.click()}>
          {busy ? 'Uploading…' : 'Choose MP4'}
        </button>
        {sample ? <button className="chip ghost try" disabled={busy} onClick={() => onJob(sample)}>See an example recipe</button> : null}
        <input ref={input} type="file" accept="video/mp4,video/quicktime" hidden onChange={(e) => { void pick(e.target.files?.[0]); e.target.value = '' }} />
        <p className="fine">Or drop it here. Up to 90 seconds, 60 MB, with sound.</p>
        {sample ? <p className="fine">Example: “Crispy Baby Corn Manchurian” by Kitchen ke kisse (Diksha), <a href="https://creativecommons.org/licenses/by/3.0/">CC BY 3.0</a>, trimmed.</p> : null}
        {error ? <p className="error" role="alert">{error}</p> : null}
        <details className="disclosure">
          <summary>What happens to the video</summary>
          <p>The video is kept only on the Andaaz Se server and deleted automatically after a few days. Amazon Bedrock receives audio excerpts, resized frames and text for transcription, visual analysis, translation and ingredient matching. The default endpoint is in the US. Nothing is published. Use a recording the cook has agreed to share for processing.</p>
        </details>
      </section>
      <ol className="guide">
        <li><strong>Hear her words</strong>Replay the original instruction in her voice.</li>
        <li><strong>See the cue</strong>Compare the pan before and during an addition when both are visible.</li>
        <li><strong>Keep the recipe</strong>Confirm missing details with the cook and print a family copy.</li>
      </ol>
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

function CookAlong({ recipe, answers, onBack, onChange }: { recipe: Recipe; answers: Record<string, Answer>; onBack: () => void; onChange: () => Promise<void> }) {
  const [i, setI] = useState(0)
  const [tab, setTab] = useState<'steps' | 'dadi' | 'card'>('steps')
  const ev = useMemo(() => Object.fromEntries(recipe.evidence.map((e) => [e.id, e])), [recipe])
  const step = recipe.steps[i]
  const evidence = step ? ev[step.evidence_id] : null
  const ingredient = step?.subject ?? null
  const open = recipe.questions.filter((q) => !answers[q.id])
  const choice = recipe.questions.find((q) => q.kind === 'choose' && q.evidence_id === step?.evidence_id)
  const stepQuestions = step ? open.filter((q) => q.evidence_id === step.evidence_id && q.kind !== 'choose') : []
  const last = i === recipe.steps.length - 1
  const media = useMediaShape(recipe)

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement
      if (e.defaultPrevented || t.closest('dialog') || tab !== 'steps' || ['INPUT', 'TEXTAREA', 'VIDEO'].includes(t.tagName) || t.closest('[role=tablist]')) return
      if (e.key === 'ArrowRight') setI((n) => Math.min(recipe.steps.length - 1, n + 1))
      if (e.key === 'ArrowLeft') setI((n) => Math.max(0, n - 1))
    }
    addEventListener('keydown', onKey)
    return () => removeEventListener('keydown', onKey)
  }, [recipe.steps.length, tab])

  return (
    <main className={`cook ${media.portrait ? 'portrait' : ''}`} style={{ '--media': media.ratio } as React.CSSProperties}>
      <header className="cook-head">
        <button className="link" onClick={onBack}>← New video</button>
        <nav className="tabs" role="tablist">
          <button role="tab" aria-selected={tab === 'steps'} onClick={() => setTab('steps')}>Cook along</button>
          <button role="tab" aria-selected={tab === 'dadi'} onClick={() => setTab('dadi')}>
            Puchho Dadi Se {open.length ? <span className="badge">{open.length}</span> : null}
          </button>
          <button role="tab" aria-selected={tab === 'card'} onClick={() => setTab('card')}>Recipe card</button>
        </nav>
      </header>

      {recipe.notes?.map((n) => <p key={n} className="status needs_confirmation">{n}</p>)}
      <div className="cook-body">
        {tab === 'card' && <RecipeCard recipe={recipe} answers={answers} go={(n) => {
          setI(n)
          setTab('steps')
          window.scrollTo(0, 0)
        }} />}
        {tab === 'steps' && step && evidence ? (
          <section className="step">
            <p className="count">Step {step.index} of {recipe.steps.length}</p>
            <progress aria-label="Recipe progress" value={step.index} max={recipe.steps.length} />
            <h2>{step.action}</h2>
            {evidence.speech ? <blockquote lang="hi">“{evidence.speech.quote}”</blockquote> : null}
            <StepPlayer key={JSON.stringify([recipe.job_id, step.evidence_id, step.clips, evidence.visual?.best_frame_id])} jobId={recipe.job_id} step={step} evidence={evidence} ingredient={ingredient} />
            {choice
              ? <MomentPicker key={choice.id} jobId={recipe.job_id} question={choice} answer={answers[choice.id]} onSaved={onChange} />
              : <Status evidence={evidence} status={step.status} reason={step.reason} />}
            {stepQuestions.length ? <button className="link ask-link" onClick={() => setTab('dadi')}>Answer this in Puchho Dadi Se →</button> : null}
            <WhyStep jobId={recipe.job_id} step={step} evidence={evidence} />
            <div className="pager">
              <button disabled={i === 0} onClick={() => setI(i - 1)}>Back</button>
              {last
                ? <button className="primary" onClick={() => setTab(open.length ? 'dadi' : 'card')}>{open.length ? `Done · ${open.length} question${open.length > 1 ? 's' : ''} for the family` : 'Done · review recipe'}</button>
                : <button className="primary" onClick={() => setI(i + 1)}>Next step</button>}
            </div>
          </section>
        ) : null}
        {tab === 'steps' && !step ? <p className="card">We could not find any cooking steps in what was said.</p> : null}

        {tab === 'dadi' ? (
          <section className="dadi">
            <h2>Questions for the family</h2>
            <p className="lede">Ask the cook. Her answer updates the recipe; the original video and words stay as they were.</p>
            {recipe.questions.length === 0 ? <p className="card">Nothing to ask. Every step and amount is settled.</p> : null}
            {recipe.questions.map((q) => <Ask key={q.id} q={q} jobId={recipe.job_id} answer={answers[q.id]} onDone={onChange} />)}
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
          <ProcessingDetails run={recipe.provenance} />
        </aside>
      </div>
    </main>
  )
}

function Status({ evidence, status, reason }: { evidence: Evidence; status: string; reason: string }) {
  if (status === 'linked' && evidence.level === 'unresolved' && evidence.visual)
    return <p className="status ok">Frame chosen by the family</p>
  if (evidence.confirmation.status !== 'none')
    return <p className="status ok">Family confirmed{evidence.confirmation.value ? `: ${evidence.confirmation.value}` : ''}</p>
  if (status === 'linked') return null
  const text = status === 'conflict'
    ? `Her words and the video disagree: she seemed to say ${evidence.conflicts[0]?.speech}, but we see ${evidence.conflicts[0]?.vision}.`
    : status === 'speech_only' ? 'We heard this, but couldn\'t see it.' : reason
  return <p className={`status ${status}`}>{text}</p>
}

function Ask({ q, jobId, answer, onDone }: { q: Question; jobId: string; answer?: Answer; onDone: () => Promise<void> }) {
  const [value, setValue] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const max = 200
  const send = async (status: 'family_confirmed' | 'family_corrected') => {
    setBusy(true)
    setErr(null)
    try { await api.answer(jobId, q.id, status, value.trim() || undefined); await onDone() }
    catch (e) { setErr((e as Error).message) }
    finally { setBusy(false) }
  }
  const browseCue = q.kind === 'cue' && !!q.review_frames?.length && (!answer || answer.status === 'family_confirmed')
  return (
    <article className={`ask ${q.kind === 'choose' || browseCue ? 'ask-choice' : answer ? 'answered' : ''}`}>
      {q.kind === 'choose' || browseCue ? null : q.frame_id ? <img src={api.frame(jobId, q.frame_id)} alt="The moment in question" /> : <div className="noframe">Not visible in the video</div>}
      <div>
        <p className="q" lang="hi">{q.text_hi}</p>
        <p className="q-en">{q.text_en}</p>
        {browseCue && <details open={!!answer}>
          <summary>{answer ? 'Family selection' : 'Find it in the original video'}</summary>
          <MomentPicker jobId={jobId} question={q} answer={answer} onSaved={onDone} />
        </details>}
        {browseCue && answer ? null : q.kind === 'choose' ? (
          <MomentPicker jobId={jobId} question={q} answer={answer} onSaved={onDone} />
        ) : answer ? <p className="status ok">Family {answer.status === 'family_confirmed' ? 'confirmed' : 'answered'}{answer.value ? `: ${answer.value}` : ''}</p> : (
          <>
            {q.kind === 'cue' && q.frame_id ? <button className="chip" disabled={busy} onClick={() => send('family_confirmed')}>Yes, this moment</button> : null}
            <label className="answer">
              <span>{q.kind === 'quantity' ? 'Her amount' : 'Her answer'}</span>
              <input value={value} maxLength={max} onChange={(e) => setValue(e.target.value)}
                placeholder={PLACEHOLDER[q.kind] ?? PLACEHOLDER.cue} />
              <span className="fine">{value.length}/{max}</span>
            </label>
            <button className="primary" disabled={busy || !value.trim()} onClick={() => send('family_corrected')}>Save her answer</button>
            {err ? <p className="error" role="alert">{err}</p> : null}
          </>
        )}
      </div>
    </article>
  )
}

/** Frames keep the recording's own shape, so a phone video is not squeezed into a wide box. */
function useMediaShape(recipe: Recipe): { ratio: string; portrait: boolean } {
  const [shape, setShape] = useState<{ ratio: string; portrait: boolean }>({ ratio: '16 / 9', portrait: false })
  const probe = recipe.evidence.find((e) => e.same_time_frame_id)?.same_time_frame_id ?? null
  useEffect(() => {
    if (!probe) return
    const img = new Image()
    img.onload = () => {
      if (img.naturalWidth && img.naturalHeight)
        setShape({ ratio: `${img.naturalWidth} / ${img.naturalHeight}`, portrait: img.naturalHeight > img.naturalWidth * 1.1 })
    }
    img.src = api.frame(recipe.job_id, probe)
  }, [recipe.job_id, probe])
  return shape
}
