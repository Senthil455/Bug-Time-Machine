import { Check, FlaskConical, GitBranch, ThumbsDown, ThumbsUp, X } from 'lucide-react'
import { ConfidenceBar } from './ConfidenceBar'
import { HypothesisStatusChip } from './badges'
import type { HypothesisOut } from '../api/types'

function EvidenceColumn({
  title,
  items,
  tone,
}: {
  title: string
  items: string[]
  tone: 'supporting' | 'contradicting'
}) {
  const supporting = tone === 'supporting'
  return (
    <div
      className={`rounded-md border p-3 ${
        supporting ? 'border-emerald-900/60 bg-emerald-950/20' : 'border-red-900/60 bg-red-950/20'
      }`}
    >
      <h4
        className={`flex items-center gap-1.5 text-[11.5px] font-semibold uppercase tracking-wider ${
          supporting ? 'text-emerald-400' : 'text-red-400'
        }`}
      >
        {supporting ? (
          <ThumbsUp className="h-3.5 w-3.5" aria-hidden="true" />
        ) : (
          <ThumbsDown className="h-3.5 w-3.5" aria-hidden="true" />
        )}
        {title} ({items.length})
      </h4>
      {items.length === 0 ? (
        <p className="mt-2 text-xs text-slate-500">None recorded.</p>
      ) : (
        <ul className="mt-2 space-y-1.5">
          {items.map((item, index) => (
            <li key={`${item}-${index}`} className="flex items-start gap-1.5 text-[13px]">
              {supporting ? (
                <Check className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-400" aria-hidden="true" />
              ) : (
                <X className="mt-0.5 h-3.5 w-3.5 shrink-0 text-red-400" aria-hidden="true" />
              )}
              <span className="text-slate-300">{item}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

export function HypothesisCard({ hypothesis }: { hypothesis: HypothesisOut }) {
  const hasSuspected =
    Boolean(hypothesis.suspected_commit) ||
    Boolean(hypothesis.suspected_file) ||
    Boolean(hypothesis.suspected_function)

  return (
    <article
      className="panel px-5 py-4"
      aria-label={`Hypothesis ${hypothesis.hypothesis_id}, rank ${hypothesis.rank}`}
    >
      <div className="flex flex-wrap items-center gap-2.5">
        <span className="mono flex h-6 min-w-8 items-center justify-center rounded border border-line bg-canvas px-2 text-[11.5px] font-medium text-slate-300">
          #{hypothesis.rank}
        </span>
        <span className="mono text-[12.5px] text-slate-500">{hypothesis.hypothesis_id}</span>
        <span className="ml-auto">
          <HypothesisStatusChip status={hypothesis.status} />
        </span>
      </div>

      <p className="mt-3 text-[15px] leading-relaxed text-slate-100">{hypothesis.description}</p>

      <div className="mt-4">
        <ConfidenceBar value={hypothesis.confidence} basis={hypothesis.confidence_basis} />
        {hypothesis.confidence_explanation ? (
          <p className="mt-2 text-[13px] leading-snug text-slate-500">
            {hypothesis.confidence_explanation}
          </p>
        ) : null}
      </div>

      <div className="mt-4 grid gap-3 md:grid-cols-2">
        <EvidenceColumn
          title="Supporting evidence"
          items={hypothesis.supporting_evidence ?? []}
          tone="supporting"
        />
        <EvidenceColumn
          title="Contradicting evidence"
          items={hypothesis.contradicting_evidence ?? []}
          tone="contradicting"
        />
      </div>

      {hasSuspected ? (
        <dl className="mt-4 grid gap-x-6 gap-y-2 border-t border-line pt-3 text-sm sm:grid-cols-3">
          <div>
            <dt className="text-[11.5px] uppercase tracking-wider text-slate-600">
              Suspected commit
            </dt>
            <dd className="mono mt-1 break-all text-sky-400">
              {hypothesis.suspected_commit ?? '—'}
            </dd>
          </div>
          <div>
            <dt className="text-[11.5px] uppercase tracking-wider text-slate-600">File</dt>
            <dd className="mono mt-1 break-all text-slate-300">{hypothesis.suspected_file ?? '—'}</dd>
          </div>
          <div>
            <dt className="text-[11.5px] uppercase tracking-wider text-slate-600">Function</dt>
            <dd className="mono mt-1 break-all text-slate-300">
              {hypothesis.suspected_function ? `${hypothesis.suspected_function}()` : '—'}
            </dd>
          </div>
        </dl>
      ) : null}

      {hypothesis.recommended_experiment ? (
        <div className="mt-4 rounded-md border-l-2 border-amber-600 bg-amber-950/20 px-3.5 py-3">
          <h4 className="flex items-center gap-1.5 text-[11.5px] font-semibold uppercase tracking-wider text-amber-400">
            <FlaskConical className="h-3.5 w-3.5" aria-hidden="true" />
            Recommended next experiment
          </h4>
          <p className="mt-1.5 text-[13.5px] leading-snug text-slate-300">
            {hypothesis.recommended_experiment}
          </p>
        </div>
      ) : null}

      {hypothesis.experiment_result ? (
        <div className="mt-3">
          <h4 className="text-[11.5px] font-semibold uppercase tracking-wider text-slate-600">
            Experiment result
          </h4>
          <pre className="log-block mt-1.5 max-h-40" aria-label="Experiment result">
            {hypothesis.experiment_result}
          </pre>
        </div>
      ) : null}

      <p className="mono mt-3 flex items-center gap-1.5 text-[11.5px] text-slate-600">
        <GitBranch className="h-3 w-3" aria-hidden="true" />
        proposed {new Date(hypothesis.created_at).toLocaleDateString()}
      </p>
    </article>
  )
}
