import { api, secs } from './api'
import type { Answer, Recipe } from './types'

type Props = {
  recipe: Recipe
  answers: Record<string, Answer>
  go: (index: number) => void
}

export function RecipeCard({ recipe, answers, go }: Props) {
  return (
    <section className="recipe-card" aria-label="Family recipe">
      <div className="card-heading">
        <div>
          <p className="eyebrow">अंदाज़ से · Family kitchen</p>
          <h2>{recipe.title || 'Our winter recipe'}</h2>
        </div>
        <button className="chip" onClick={() => window.print()}>Print / Save PDF</button>
      </div>
      <p className="fine">From a {Math.round(recipe.duration_ms / 1000)} second video excerpt. Some steps or amounts may be missing.</p>
      {recipe.steps.map((s, i) => {
        const e = recipe.evidence.find(x => x.id === s.evidence_id)!
        const confirmed = s.status === 'linked' && e.level !== 'verified' && e.confirmation.status !== 'none'
        const image = s.status === 'linked' && e.visual?.best_frame_id
        const questions = recipe.questions.filter(q => q.evidence_id === e.id)
        return (
          <article key={e.id} className="card-step">
            <div>
              <p className="count">Step {s.index}</p>
              <h3>{s.action}</h3>
              {e.speech && <p lang="hi">“{e.speech.quote}”</p>}
              {e.visual?.cue && image && <p>In the pan · {e.visual.cue}</p>}
              {!image && <p className="fine">{s.status === 'conflict' ? 'Check the ingredient with the cook.' : 'No visual cue confirmed.'}</p>}
              {questions.map(q => {
                const a = answers[q.id]
                if (q.kind === 'choose' || (q.kind === 'cue' && confirmed) || (q.kind === 'quantity' && q.subject)) return null
                return <p key={q.id} className="card-question">{q.text_en} <strong>{a?.value || (a ? 'Confirmed' : 'Ask the cook')}</strong></p>
              })}
              <button className="link" onClick={() => go(i)}>Open step {s.index} →</button>
            </div>
            {image && <figure><img src={api.frame(recipe.job_id, image)} alt={s.action} />
              <figcaption>{confirmed ? 'Family pick' : 'Video cue'} · {secs(Number(image.slice(1)))}</figcaption>
            </figure>}
          </article>
        )
      })}
      {!recipe.steps.length && <p>No instructions were found in this video.</p>}
    </section>
  )
}
