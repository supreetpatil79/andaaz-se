import type { Recipe } from './types'

const purpose: Record<string, string> = {
  speech: 'Speech transcription',
  localise: 'Phrase timing',
  speech_alt: 'Second reading',
  vision: 'Visual observations',
  meaning: 'English translation',
  foods: 'Ingredient names',
}

export function ProcessingDetails({ run }: { run: Recipe['provenance'] }) {
  const calls = run.calls.filter(c => c.provider === 'bedrock')
  const models = [...new Set(calls.map(c => c.model))]
  const requests = calls.filter(c => !c.cached).length
  // Custom model identifiers can be ARNs containing account information.
  const label = (model: string) =>
    model.includes('arn:') || /\d{12}/.test(model) ? 'Custom model' : model

  return (
    <details className="run-log">
      <summary>Processing details</summary>
      <p>Pipeline {run.pipeline_version} · {(run.latency_ms / 1000).toFixed(1)} s</p>
      {models.length ? (
        <>
          <h4>Amazon Bedrock</h4>
          <p className="fine">Recorded when this recipe was processed. Matching runs locally.</p>
          <p>{requests} requests · {calls.length - requests} cache hits</p>
          {models.map(model => {
            const group = calls.filter(c => c.model === model)
            const stages = [...new Set(group.map(c => purpose[c.stage] ?? c.stage))]
            return (
              <div key={model} className="run-model">
                <strong>{stages.join(' · ')}</strong>
                <code>{label(model)}</code>
                <span>{group.filter(c => !c.cached).length} requests · {group.filter(c => c.cached).length} cached</span>
              </div>
            )
          })}
          {run.est_cost_usd > 0 && <p>Estimated cost for this run · ${run.est_cost_usd.toFixed(4)}</p>}
        </>
      ) : <p>No Bedrock calls recorded for this run.</p>}
      {run.stages.filter(s => s.cached).length > 0 &&
        <p>Reused stages · {run.stages.filter(s => s.cached).map(s => s.name).join(', ')}</p>}
    </details>
  )
}
