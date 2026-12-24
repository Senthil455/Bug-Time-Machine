import { useRef, useState, type ChangeEvent, type FormEvent, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  CircleAlert,
  FileText,
  Loader2,
  Terminal,
  Trash2,
  Upload,
  Wrench,
} from 'lucide-react'
import {
  useCreateIncident,
  useCreateInvestigation,
  useUploadLogs,
} from '../api/queries'
import { errorCode, errorMessage } from '../api/client'
import type { Severity } from '../api/types'
import { PageHeader } from '../components/PageHeader'
import { Panel } from '../components/Panel'
import { useToast } from '../components/toast/toastContext'

const MAX_LOG_BYTES = 5 * 1024 * 1024
const SHA_PATTERN = /^[0-9a-f]{7,40}$/i

interface FormValues {
  title: string
  description: string
  severity: Severity | ''
  repository_location: string
  known_working_revision: string
  known_failing_revision: string
}

type FormErrors = Partial<Record<keyof FormValues | 'logFile', string>>

const INITIAL_VALUES: FormValues = {
  title: '',
  description: '',
  severity: '',
  repository_location: '',
  known_working_revision: '',
  known_failing_revision: '',
}

function validate(values: FormValues, logFile: File | null): FormErrors {
  const errors: FormErrors = {}

  if (!values.title.trim()) {
    errors.title = 'Incident title is required'
  } else if (values.title.trim().length < 4) {
    errors.title = 'Title must be at least 4 characters'
  }

  if (!values.description.trim()) {
    errors.description = 'Description is required'
  } else if (values.description.trim().length < 10) {
    errors.description = 'Describe the failure in at least 10 characters'
  }

  if (!values.severity) {
    errors.severity = 'Select a severity'
  }

  if (!values.repository_location.trim()) {
    errors.repository_location = 'Repository location is required'
  }

  if (values.known_working_revision.trim() && !SHA_PATTERN.test(values.known_working_revision.trim())) {
    errors.known_working_revision = 'Enter a git SHA (7–40 hex characters)'
  }

  if (values.known_failing_revision.trim() && !SHA_PATTERN.test(values.known_failing_revision.trim())) {
    errors.known_failing_revision = 'Enter a git SHA (7–40 hex characters)'
  }

  if (values.known_working_revision.trim() && values.known_failing_revision.trim()) {
    if (values.known_working_revision.trim() === values.known_failing_revision.trim()) {
      errors.known_failing_revision = 'Working and failing revisions must differ'
    }
  }

  if (logFile && logFile.size > MAX_LOG_BYTES) {
    errors.logFile = 'Log file must be smaller than 5 MB'
  }

  return errors
}

interface FieldProps {
  id: string
  label: string
  error?: string
  hint?: string
  required?: boolean
  children: ReactNode
}

function Field({ id, label, error, hint, required, children }: FieldProps) {
  return (
    <div>
      <label htmlFor={id} className="field-label">
        {label}
        {required ? (
          <span className="ml-1 text-red-400" aria-hidden="true">
            *
          </span>
        ) : null}
      </label>
      {children}
      {error ? (
        <p className="field-error" id={`${id}-error`}>
          <CircleAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          {error}
        </p>
      ) : hint ? (
        <p className="mt-1.5 text-xs text-slate-500" id={`${id}-hint`}>
          {hint}
        </p>
      ) : null}
    </div>
  )
}

function describeSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export function NewInvestigationPage() {
  const navigate = useNavigate()
  const toast = useToast()

  const [values, setValues] = useState<FormValues>(INITIAL_VALUES)
  const [errors, setErrors] = useState<FormErrors>({})
  const [logFile, setLogFile] = useState<File | null>(null)
  const [formError, setFormError] = useState<unknown>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)

  const createIncident = useCreateIncident()
  const uploadLogs = useUploadLogs()
  const createInvestigation = useCreateInvestigation()

  const pending = createIncident.isPending || uploadLogs.isPending || createInvestigation.isPending

  function setValue<K extends keyof FormValues>(key: K, value: FormValues[K]) {
    setValues((current) => ({ ...current, [key]: value }))
    setErrors((current) => {
      if (!current[key]) return current
      const next = { ...current }
      delete next[key]
      return next
    })
  }

  function onFileChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0] ?? null
    setLogFile(file)
    setErrors((current) => {
      const next = { ...current }
      if (file && file.size > MAX_LOG_BYTES) {
        next.logFile = 'Log file must be smaller than 5 MB'
      } else {
        delete next.logFile
      }
      return next
    })
  }

  function clearFile() {
    setLogFile(null)
    if (fileInputRef.current) fileInputRef.current.value = ''
    setErrors((current) => {
      if (!current.logFile) return current
      const next = { ...current }
      delete next.logFile
      return next
    })
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setFormError(null)

    const validationErrors = validate(values, logFile)
    setErrors(validationErrors)
    if (Object.keys(validationErrors).length > 0) return

    try {
      const incident = await createIncident.mutateAsync({
        title: values.title.trim(),
        description: values.description.trim(),
        severity: values.severity as Severity,
        repository_location: values.repository_location.trim(),
        known_working_revision: values.known_working_revision.trim() || null,
        known_failing_revision: values.known_failing_revision.trim() || null,
      })

      if (logFile) {
        await uploadLogs.mutateAsync({ incidentId: incident.id, file: logFile })
      }

      const investigation = await createInvestigation.mutateAsync({ incident_id: incident.id })

      toast.push({
        tone: 'success',
        message: 'Investigation created',
        detail: `incident ${incident.id}`,
      })
      navigate(`/investigations/${investigation.id}`)
    } catch (error) {
      setFormError(error)
      toast.push({
        tone: 'error',
        message: errorMessage(error),
        detail: errorCode(error) ?? undefined,
      })
    }
  }

  return (
    <div>
      <PageHeader
        title="New investigation"
        description="Record the incident, attach the failing logs, and open a forensic workspace."
      />

      <div className="grid gap-5 xl:grid-cols-3">
        <form onSubmit={onSubmit} noValidate className="space-y-5 xl:col-span-2">
          <Panel title="Incident details" description="What broke, where, and how badly">
            <div className="space-y-4">
              <Field id="title" label="Incident title" error={errors.title} required>
                <input
                  id="title"
                  name="title"
                  type="text"
                  className="field-input"
                  placeholder="Checkout service returns 500 on payment retry"
                  value={values.title}
                  onChange={(event) => setValue('title', event.target.value)}
                  aria-invalid={Boolean(errors.title)}
                  aria-describedby={errors.title ? 'title-error' : undefined}
                  autoComplete="off"
                />
              </Field>

              <Field id="description" label="Description" error={errors.description} required>
                <textarea
                  id="description"
                  name="description"
                  rows={5}
                  className="field-input resize-y"
                  placeholder="Observed behaviour, expected behaviour, impact, and any known reproduction steps."
                  value={values.description}
                  onChange={(event) => setValue('description', event.target.value)}
                  aria-invalid={Boolean(errors.description)}
                  aria-describedby={errors.description ? 'description-error' : undefined}
                />
              </Field>

              <div className="grid gap-4 sm:grid-cols-2">
                <Field
                  id="severity"
                  label="Severity"
                  error={errors.severity}
                  hint="Drives investigation priority"
                  required
                >
                  <select
                    id="severity"
                    name="severity"
                    className="field-input"
                    value={values.severity}
                    onChange={(event) => setValue('severity', event.target.value as Severity | '')}
                    aria-invalid={Boolean(errors.severity)}
                    aria-describedby={errors.severity ? 'severity-error' : 'severity-hint'}
                  >
                    <option value="">Select severity…</option>
                    <option value="sev1">SEV1 — critical, customers blocked</option>
                    <option value="sev2">SEV2 — major degradation</option>
                    <option value="sev3">SEV3 — minor, workaround exists</option>
                    <option value="sev4">SEV4 — cosmetic / internal</option>
                  </select>
                </Field>

                <Field
                  id="repository_location"
                  label="Repository location"
                  error={errors.repository_location}
                  hint="Local path or git URL the agent will inspect"
                  required
                >
                  <input
                    id="repository_location"
                    name="repository_location"
                    type="text"
                    className="field-input mono"
                    placeholder="/srv/repos/checkout-service"
                    value={values.repository_location}
                    onChange={(event) => setValue('repository_location', event.target.value)}
                    aria-invalid={Boolean(errors.repository_location)}
                    aria-describedby={
                      errors.repository_location ? 'repository_location-error' : 'repository_location-hint'
                    }
                    autoComplete="off"
                  />
                </Field>
              </div>
            </div>
          </Panel>

          <Panel
            title="Failing logs"
            description="Optional — uploaded as a multipart file after the incident is created"
          >
            <input
              ref={fileInputRef}
              id="log_file"
              type="file"
              className="sr-only"
              onChange={onFileChange}
              aria-describedby={errors.logFile ? 'log_file-error' : 'log_file-hint'}
              aria-invalid={Boolean(errors.logFile)}
            />
            {logFile ? (
              <div className="flex items-center gap-3 rounded-md border border-line bg-[#0c1117] px-3 py-2.5">
                <FileText className="h-4 w-4 shrink-0 text-slate-500" aria-hidden="true" />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm text-slate-200" title={logFile.name}>
                    {logFile.name}
                  </p>
                  <p className="mono text-[11.5px] text-slate-500">{describeSize(logFile.size)}</p>
                </div>
                <button type="button" className="btn-secondary px-2.5 py-1.5 text-xs" onClick={clearFile}>
                  <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                  Remove
                </button>
              </div>
            ) : (
              <label
                htmlFor="log_file"
                className="flex cursor-pointer flex-col items-center gap-2 rounded-md border border-dashed border-line-strong px-4 py-8 text-center transition-colors hover:border-sky-700 hover:bg-raised/60"
              >
                <Upload className="h-5 w-5 text-slate-500" aria-hidden="true" />
                <span className="text-sm text-slate-300">Choose a log file</span>
                <span className="text-xs text-slate-500">Plain text or .log, up to 5 MB</span>
              </label>
            )}
            {errors.logFile ? (
              <p className="field-error" id="log_file-error">
                <CircleAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                {errors.logFile}
              </p>
            ) : (
              <p className="mt-2 text-xs text-slate-500" id="log_file-hint">
                Optional. Uploaded via <span className="mono">POST /incidents/&#123;id&#125;/logs</span>.
              </p>
            )}
          </Panel>

          <Panel title="Known revisions" description="Optional bounds for the bisection window">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field
                id="known_working_revision"
                label="Known working revision"
                error={errors.known_working_revision}
                hint="Last SHA that behaved correctly"
              >
                <input
                  id="known_working_revision"
                  name="known_working_revision"
                  type="text"
                  className="field-input mono"
                  placeholder="e.g. 9f3a1c2"
                  value={values.known_working_revision}
                  onChange={(event) => setValue('known_working_revision', event.target.value)}
                  aria-invalid={Boolean(errors.known_working_revision)}
                  aria-describedby={
                    errors.known_working_revision
                      ? 'known_working_revision-error'
                      : 'known_working_revision-hint'
                  }
                  autoComplete="off"
                />
              </Field>
              <Field
                id="known_failing_revision"
                label="Known failing revision"
                error={errors.known_failing_revision}
                hint="First SHA that exhibits the failure"
              >
                <input
                  id="known_failing_revision"
                  name="known_failing_revision"
                  type="text"
                  className="field-input mono"
                  placeholder="e.g. 4b7e88d"
                  value={values.known_failing_revision}
                  onChange={(event) => setValue('known_failing_revision', event.target.value)}
                  aria-invalid={Boolean(errors.known_failing_revision)}
                  aria-describedby={
                    errors.known_failing_revision
                      ? 'known_failing_revision-error'
                      : 'known_failing_revision-hint'
                  }
                  autoComplete="off"
                />
              </Field>
            </div>
          </Panel>

          {formError ? (
            <div role="alert" className="rounded-lg border border-red-900/70 bg-red-950/30 px-4 py-3">
              <p className="flex items-center gap-2 text-sm font-medium text-red-200">
                <CircleAlert className="h-4 w-4" aria-hidden="true" />
                Could not create the investigation
              </p>
              <p className="mt-1 text-sm text-red-300/90">{errorMessage(formError)}</p>
              {errorCode(formError) ? (
                <p className="mono mt-1 text-slate-500">error code: {errorCode(formError)}</p>
              ) : null}
            </div>
          ) : null}

          <div className="flex items-center gap-3">
            <button type="submit" className="btn-primary" disabled={pending}>
              {pending ? (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              ) : (
                <Wrench className="h-4 w-4" aria-hidden="true" />
              )}
              {pending ? 'Creating investigation…' : 'Create investigation'}
            </button>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => {
                setValues(INITIAL_VALUES)
                setErrors({})
                setFormError(null)
                clearFile()
              }}
              disabled={pending}
            >
              Reset
            </button>
          </div>
        </form>

        <aside className="space-y-5">
          <Panel title="What happens next">
            <ol className="space-y-4 text-sm text-slate-400">
              <li className="flex gap-3">
                <span className="mono flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-line bg-raised text-[11px] text-slate-400">
                  1
                </span>
                <span>
                  The incident is recorded with severity, repository and revision bounds.
                </span>
              </li>
              <li className="flex gap-3">
                <span className="mono flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-line bg-raised text-[11px] text-slate-400">
                  2
                </span>
                <span>
                  If provided, the log file is uploaded as a multipart artifact and parsed for
                  anomalies.
                </span>
              </li>
              <li className="flex gap-3">
                <span className="mono flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-line bg-raised text-[11px] text-slate-400">
                  3
                </span>
                <span>A draft investigation is created and you land in its workspace.</span>
              </li>
              <li className="flex gap-3">
                <span className="mono flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-line bg-raised text-[11px] text-slate-400">
                  4
                </span>
                <span>
                  Press <span className="text-slate-200">Start investigation</span> to run the
                  forensic agent; progress streams in live.
                </span>
              </li>
            </ol>
          </Panel>

          <Panel title="Before you start">
            <ul className="space-y-2.5 text-sm text-slate-400">
              <li className="flex gap-2.5">
                <Terminal className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-600" aria-hidden="true" />
                Ensure the repository path is reachable from the backend host.
              </li>
              <li className="flex gap-2.5">
                <Terminal className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-600" aria-hidden="true" />
                Narrowing working/failing revisions shortens the bisection.
              </li>
              <li className="flex gap-2.5">
                <Terminal className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-600" aria-hidden="true" />
                Attach the raw log when possible — evidence quality drives confidence labels.
              </li>
            </ul>
          </Panel>
        </aside>
      </div>
    </div>
  )
}
