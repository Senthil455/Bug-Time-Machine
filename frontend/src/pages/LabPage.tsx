import { useMemo, useState, type FormEvent } from 'react'
import { useParams } from 'react-router-dom'
import { CircleAlert, FlaskConical, Loader2, Play, ShieldAlert } from 'lucide-react'
import { useCreateExperiment, useInvestigation } from '../api/queries'
import { errorCode, errorMessage } from '../api/client'
import type { ExperimentOut } from '../api/types'
import { PageHeader } from '../components/PageHeader'
import { Panel } from '../components/Panel'
import { ExperimentStatusChip, ReproductionChip } from '../components/badges'
import { EmptyState, ErrorState, LoadingState } from '../components/states'
import { useToast } from '../components/toast/toastContext'
import { formatDateTime, formatDuration } from '../lib/format'

interface LaunchFormState {
  revision_a: string
  revision_b: string
  test_command: string
  authorized_by: string
}

type LaunchErrors = Partial<Record<keyof LaunchFormState | 'confirm', string>>

const INITIAL_FORM: LaunchFormState = {
  revision_a: '',
  revision_b: '',
  test_command: '',
  authorized_by: '',
}

function validateLaunch(values: LaunchFormState, confirm: boolean): LaunchErrors {
  const errors: LaunchErrors = {}
  if (!values.revision_a.trim()) errors.revision_a = 'Revision A is required'
  if (!values.test_command.trim()) errors.test_command = 'Test command is required'
  if (!values.authorized_by.trim()) errors.authorized_by = 'Authorised-by name is required'
  if (!confirm) errors.confirm = 'Explicit confirmation is required'
  return errors
}

function ExperimentCard({ experiment }: { experiment: ExperimentOut }) {
  return (
    <article className="panel px-4 py-3.5" aria-label={`Experiment ${experiment.id}`}>
      <div className="flex flex-wrap items-center gap-2">
        <ExperimentStatusChip status={experiment.status} />
        <ReproductionChip reproduction={experiment.reproduction} />
        <span className="mono ml-auto text-[11.5px] text-slate-600">
          {formatDateTime(experiment.authorized_at)}
        </span>
      </div>

      <div className="mt-3 grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2 xl:grid-cols-4">
        <div>
          <p className="text-[11.5px] uppercase tracking-wider text-slate-600">Revision A</p>
          <p className="mono mt-1 break-all text-sky-400">{experiment.revision_a}</p>
        </div>
        <div>
          <p className="text-[11.5px] uppercase tracking-wider text-slate-600">Revision B</p>
          <p className="mono mt-1 break-all text-sky-400/70">{experiment.revision_b ?? '—'}</p>
        </div>
        <div>
          <p className="text-[11.5px] uppercase tracking-wider text-slate-600">Exit code</p>
          <p className="mono mt-1 text-slate-200">{experiment.exit_code}</p>
        </div>
        <div>
          <p className="text-[11.5px] uppercase tracking-wider text-slate-600">Duration</p>
          <p className="mono mt-1 text-slate-200">{formatDuration(experiment.duration_seconds)}</p>
        </div>
      </div>

      <div className="mt-3">
        <p className="text-[11.5px] uppercase tracking-wider text-slate-600">Test command</p>
        <pre className="log-block mt-1.5" aria-label="Experiment command">
          {experiment.test_command}
        </pre>
      </div>

      {experiment.output_excerpt ? (
        <div className="mt-3">
          <p className="text-[11.5px] uppercase tracking-wider text-slate-600">Output excerpt</p>
          <pre className="log-block mt-1.5 max-h-64" aria-label="Experiment output excerpt">
            {experiment.output_excerpt}
          </pre>
        </div>
      ) : null}

      {experiment.stderr_excerpt ? (
        <div className="mt-3">
          <p className="text-[11.5px] uppercase tracking-wider text-slate-600">Stderr excerpt</p>
          <pre className="log-block mt-1.5 max-h-40 text-red-300" aria-label="Experiment stderr excerpt">
            {experiment.stderr_excerpt}
          </pre>
        </div>
      ) : null}

      {experiment.error ? (
        <p className="mt-3 rounded-md border border-red-900/70 bg-red-950/30 px-3 py-2 text-sm text-red-300">
          {experiment.error}
        </p>
      ) : null}

      <p className="mono mt-3 text-[11.5px] text-slate-600">
        authorised by {experiment.authorized_by ?? '—'}
      </p>
    </article>
  )
}

export function LabPage() {
  const { id } = useParams()
  const investigation = useInvestigation(id)
  const createExperiment = useCreateExperiment(id)
  const toast = useToast()

  const [values, setValues] = useState<LaunchFormState>(INITIAL_FORM)
  const [confirm, setConfirm] = useState(false)
  const [errors, setErrors] = useState<LaunchErrors>({})
  const [formError, setFormError] = useState<unknown>(null)
  const [createdLocally, setCreatedLocally] = useState<ExperimentOut[]>([])

  const experiments = useMemo(() => {
    const serverExperiments = investigation.data?.experiments ?? []
    const byId = new Map<string, ExperimentOut>()
    for (const experiment of serverExperiments) byId.set(experiment.id, experiment)
    for (const experiment of createdLocally) byId.set(experiment.id, experiment)
    return [...byId.values()].sort((a, b) => {
      const aTime = Date.parse(a.authorized_at ?? '') || 0
      const bTime = Date.parse(b.authorized_at ?? '') || 0
      return bTime - aTime
    })
  }, [investigation.data, createdLocally])

  function setValue(key: keyof LaunchFormState, value: string) {
    setValues((current) => ({ ...current, [key]: value }))
    setErrors((current) => {
      if (!current[key]) return current
      const next = { ...current }
      delete next[key]
      return next
    })
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setFormError(null)

    const validation = validateLaunch(values, confirm)
    setErrors(validation)
    if (Object.keys(validation).length > 0) return

    try {
      const experiment = await createExperiment.mutateAsync({
        revision_a: values.revision_a.trim(),
        revision_b: values.revision_b.trim() || null,
        test_command: values.test_command.trim(),
        authorized_by: values.authorized_by.trim(),
        confirm: true,
      })
      setCreatedLocally((current) => [experiment, ...current])
      setValues({ ...INITIAL_FORM, authorized_by: values.authorized_by })
      setConfirm(false)
      setErrors({})
      toast.push({
        tone: 'success',
        message: 'Experiment queued',
        detail: `status: ${experiment.status}`,
      })
    } catch (error) {
      setFormError(error)
      toast.push({
        tone: 'error',
        message: errorMessage(error),
        detail: errorCode(error) ?? undefined,
      })
    }
  }

  const pending = createExperiment.isPending
  const canSubmit = confirm && !pending

  return (
    <div>
      <PageHeader
        title="Reproduction lab"
        description="Run controlled experiments that try to reproduce the failure at specific revisions."
        backTo={`/investigations/${id ?? ''}`}
        backLabel="Investigation workspace"
      />

      <div className="grid gap-5 xl:grid-cols-3">
        <div className="space-y-4 xl:col-span-2">
          {investigation.isLoading ? (
            <div className="panel">
              <LoadingState label="Loading experiments…" />
            </div>
          ) : investigation.isError ? (
            <ErrorState
              error={investigation.error}
              onRetry={() => void investigation.refetch()}
              title="Could not load experiments"
            />
          ) : experiments.length === 0 ? (
            <EmptyState
              icon={FlaskConical}
              title="No experiments yet"
              description="Launch the first reproduction experiment with the form — the agent will run the test command at each revision and classify the result."
            />
          ) : (
            <div className="space-y-4">
              {experiments.map((experiment) => (
                <ExperimentCard key={experiment.id} experiment={experiment} />
              ))}
            </div>
          )}
        </div>

        <form onSubmit={onSubmit} noValidate className="space-y-4">
          <Panel
            title="Launch experiment"
            description="POST /investigations/{id}/experiments"
            bodyClassName="px-4 py-4"
          >
            <div className="space-y-4">
              <div>
                <label htmlFor="revision_a" className="field-label">
                  Revision A<span className="ml-1 text-red-400">*</span>
                </label>
                <input
                  id="revision_a"
                  type="text"
                  className="field-input mono"
                  placeholder="sha under test"
                  value={values.revision_a}
                  onChange={(event) => setValue('revision_a', event.target.value)}
                  aria-invalid={Boolean(errors.revision_a)}
                  aria-describedby={errors.revision_a ? 'revision_a-error' : undefined}
                  autoComplete="off"
                />
                {errors.revision_a ? (
                  <p className="field-error" id="revision_a-error">
                    <CircleAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                    {errors.revision_a}
                  </p>
                ) : null}
              </div>

              <div>
                <label htmlFor="revision_b" className="field-label">
                  Revision B <span className="text-slate-600">(optional)</span>
                </label>
                <input
                  id="revision_b"
                  type="text"
                  className="field-input mono"
                  placeholder="comparison sha"
                  value={values.revision_b}
                  onChange={(event) => setValue('revision_b', event.target.value)}
                  autoComplete="off"
                />
                <p className="mt-1.5 text-xs text-slate-500">
                  Leave empty to test a single revision.
                </p>
              </div>

              <div>
                <label htmlFor="test_command" className="field-label">
                  Test command<span className="ml-1 text-red-400">*</span>
                </label>
                <input
                  id="test_command"
                  type="text"
                  className="field-input mono"
                  placeholder="python -m pytest -q"
                  value={values.test_command}
                  onChange={(event) => setValue('test_command', event.target.value)}
                  aria-invalid={Boolean(errors.test_command)}
                  aria-describedby={errors.test_command ? 'test_command-error' : undefined}
                  autoComplete="off"
                />
                {errors.test_command ? (
                  <p className="field-error" id="test_command-error">
                    <CircleAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                    {errors.test_command}
                  </p>
                ) : null}
                <p className="mt-1.5 text-xs text-slate-500">
                  Validated against the backend allow-list.
                </p>
              </div>

              <div>
                <label htmlFor="authorized_by" className="field-label">
                  Authorised by<span className="ml-1 text-red-400">*</span>
                </label>
                <input
                  id="authorized_by"
                  type="text"
                  className="field-input"
                  placeholder="analyst-name"
                  value={values.authorized_by}
                  onChange={(event) => setValue('authorized_by', event.target.value)}
                  aria-invalid={Boolean(errors.authorized_by)}
                  aria-describedby={errors.authorized_by ? 'authorized_by-error' : undefined}
                  autoComplete="off"
                />
                {errors.authorized_by ? (
                  <p className="field-error" id="authorized_by-error">
                    <CircleAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                    {errors.authorized_by}
                  </p>
                ) : null}
              </div>

              <div
                className={`rounded-md border px-3.5 py-3 ${
                  confirm ? 'border-amber-700 bg-amber-950/30' : 'border-line bg-[#0c1117]'
                }`}
              >
                <label htmlFor="confirm_experiment" className="flex cursor-pointer items-start gap-2.5">
                  <input
                    id="confirm_experiment"
                    type="checkbox"
                    checked={confirm}
                    onChange={(event) => {
                      setConfirm(event.target.checked)
                      setErrors((current) => {
                        if (!current.confirm) return current
                        const next = { ...current }
                        delete next.confirm
                        return next
                      })
                    }}
                    className="mt-0.5 h-4 w-4 shrink-0 rounded border-slate-600 bg-canvas accent-amber-500"
                    aria-describedby={errors.confirm ? 'confirm-error' : 'confirm-hint'}
                  />
                  <span className="text-[13px] leading-snug text-slate-300">
                    I understand this executes a real test command against the repository and I am
                    authorised to run it.
                  </span>
                </label>
                {errors.confirm ? (
                  <p className="field-error" id="confirm-error">
                    <CircleAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                    {errors.confirm}
                  </p>
                ) : (
                  <p className="mt-2 flex items-start gap-1.5 text-xs text-amber-400/80" id="confirm-hint">
                    <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                    The API returns 403 without this confirmation.
                  </p>
                )}
              </div>

              {formError ? (
                <div role="alert" className="rounded-md border border-red-900/70 bg-red-950/30 px-3 py-2.5">
                  <p className="text-sm font-medium text-red-200">Could not launch experiment</p>
                  <p className="mt-1 text-sm text-red-300/90">{errorMessage(formError)}</p>
                  {errorCode(formError) ? (
                    <p className="mono mt-1 text-slate-500">error code: {errorCode(formError)}</p>
                  ) : null}
                </div>
              ) : null}

              <button type="submit" className="btn-primary w-full" disabled={!canSubmit}>
                {pending ? (
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                ) : (
                  <Play className="h-4 w-4" aria-hidden="true" />
                )}
                Launch experiment
              </button>
            </div>
          </Panel>
        </form>
      </div>
    </div>
  )
}
