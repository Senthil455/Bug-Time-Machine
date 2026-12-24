import { useState } from 'react'
import { useParams } from 'react-router-dom'
import { Download, FileJson, Loader2, ScrollText } from 'lucide-react'
import { fetchReportMarkdown, useReportJson } from '../api/queries'
import { downloadBlob } from '../api/download'
import { errorMessage } from '../api/client'
import { REPORT_SECTIONS } from '../api/types'
import { PageHeader } from '../components/PageHeader'
import { Panel } from '../components/Panel'
import { EmptyState, ErrorState, LoadingState } from '../components/states'
import { useToast } from '../components/toast/toastContext'
import { formatDateTime } from '../lib/format'

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function cellText(value: unknown): string {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'string') return value
  if (typeof value === 'number' || typeof value === 'boolean') return String(value)
  return JSON.stringify(value)
}

function ReportTable({ rows }: { rows: Record<string, unknown>[] }) {
  const columns: string[] = []
  for (const row of rows.slice(0, 25)) {
    for (const key of Object.keys(row)) {
      if (!columns.includes(key)) columns.push(key)
    }
  }
  const visible = columns.slice(0, 6)

  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[560px] border-collapse text-left text-[13px]">
        <thead>
          <tr className="border-b border-line text-[11.5px] uppercase tracking-wider text-slate-500">
            {visible.map((column) => (
              <th key={column} scope="col" className="px-3 py-2 font-medium">
                {column.replace(/_/g, ' ')}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={index} className="border-b border-line/70 align-top last:border-0">
              {visible.map((column) => (
                <td
                  key={column}
                  className={`px-3 py-2.5 text-slate-300 ${
                    typeof row[column] === 'object' ? 'mono text-[11.5px]' : ''
                  }`}
                >
                  {cellText(row[column])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function ReportValue({ value }: { value: unknown }) {
  if (value === null || value === undefined) {
    return <p className="text-sm text-slate-500">Not provided.</p>
  }

  if (typeof value === 'string') {
    return (
      <p className="whitespace-pre-wrap text-sm leading-relaxed text-slate-300">{value}</p>
    )
  }

  if (typeof value === 'number' || typeof value === 'boolean') {
    return <p className="mono text-sm text-slate-300">{String(value)}</p>
  }

  if (Array.isArray(value)) {
    if (value.length === 0) return <p className="text-sm text-slate-500">None recorded.</p>
    if (value.every((entry) => typeof entry === 'string')) {
      return (
        <ul className="space-y-2">
          {value.map((entry, index) => (
            <li key={index} className="flex gap-2.5 text-sm text-slate-300">
              <span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-slate-600" aria-hidden="true" />
              <span>{entry}</span>
            </li>
          ))}
        </ul>
      )
    }
    if (value.every((entry) => isPlainObject(entry))) {
      return <ReportTable rows={value as Record<string, unknown>[]} />
    }
    return (
      <ul className="space-y-2">
        {value.map((entry, index) => (
          <li key={index} className="mono text-sm text-slate-300">
            {cellText(entry)}
          </li>
        ))}
      </ul>
    )
  }

  if (isPlainObject(value)) {
    const entries = Object.entries(value)
    if (entries.length === 0) return <p className="text-sm text-slate-500">Empty.</p>
    return (
      <dl className="grid gap-x-6 gap-y-2.5 text-sm sm:grid-cols-2">
        {entries.map(([key, entry]) => (
          <div key={key} className={typeof entry === 'object' && entry !== null ? 'sm:col-span-2' : ''}>
            <dt className="text-[11.5px] uppercase tracking-wider text-slate-600">
              {key.replace(/_/g, ' ')}
            </dt>
            <dd
              className={
                typeof entry === 'string'
                  ? 'mt-1 text-slate-300'
                  : 'mono mt-1 break-all text-slate-300'
              }
            >
              {cellText(entry)}
            </dd>
          </div>
        ))}
      </dl>
    )
  }

  return <p className="mono text-sm text-slate-300">{String(value)}</p>
}

export function ReportPage() {
  const { id } = useParams()
  const report = useReportJson(id)
  const toast = useToast()
  const [exporting, setExporting] = useState<'json' | 'markdown' | null>(null)

  async function onExportJson() {
    if (!report.data || !id) return
    setExporting('json')
    try {
      downloadBlob(
        JSON.stringify(report.data, null, 2),
        `bug-time-machine-report-${id}.json`,
        'application/json',
      )
      toast.push({ tone: 'success', message: 'Report exported as JSON' })
    } catch (error) {
      toast.push({ tone: 'error', message: errorMessage(error) })
    } finally {
      setExporting(null)
    }
  }

  async function onExportMarkdown() {
    if (!id) return
    setExporting('markdown')
    try {
      const markdown = await fetchReportMarkdown(id)
      downloadBlob(markdown, `bug-time-machine-report-${id}.md`, 'text/markdown;charset=utf-8')
      toast.push({ tone: 'success', message: 'Report exported as Markdown' })
    } catch (error) {
      toast.push({ tone: 'error', message: errorMessage(error) })
    } finally {
      setExporting(null)
    }
  }

  const data = report.data
  const presentSections = data
    ? REPORT_SECTIONS.filter(
        (section) => data[section.key] !== undefined && data[section.key] !== null,
      )
    : []

  return (
    <div className="mx-auto max-w-5xl">
      <PageHeader
        title="Investigation report"
        description="Structured forensic report generated by the investigation agent."
        backTo={`/investigations/${id ?? ''}`}
        backLabel="Investigation workspace"
        actions={
          <>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => void onExportJson()}
              disabled={!data || exporting !== null}
            >
              {exporting === 'json' ? (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              ) : (
                <FileJson className="h-4 w-4" aria-hidden="true" />
              )}
              Export JSON
            </button>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => void onExportMarkdown()}
              disabled={exporting !== null || !id}
            >
              {exporting === 'markdown' ? (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              ) : (
                <Download className="h-4 w-4" aria-hidden="true" />
              )}
              Export Markdown
            </button>
          </>
        }
      />

      {report.isLoading ? (
        <div className="panel">
          <LoadingState label="Generating report…" />
        </div>
      ) : report.isError ? (
        <ErrorState
          error={report.error}
          onRetry={() => void report.refetch()}
          title="Report is not available yet"
        />
      ) : !data || presentSections.length === 0 ? (
        <EmptyState
          icon={ScrollText}
          title="The report has no sections yet"
          description="Run the investigation to completion — the agent fills in the executive summary, timeline, ranked hypotheses and conclusion."
        />
      ) : (
        <div className="space-y-4">
          <div className="panel flex flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3 text-[13px] text-slate-400">
            {data.generated_at ? (
              <span className="mono">
                generated {formatDateTime(data.generated_at)}
              </span>
            ) : null}
            {data.investigation_id ? (
              <span className="mono">investigation {data.investigation_id}</span>
            ) : null}
            <span className="mono ml-auto text-slate-600">
              {presentSections.length} of {REPORT_SECTIONS.length} sections
            </span>
          </div>

          {presentSections.map((section, index) => (
            <Panel
              key={section.key}
              title={section.title}
              actions={
                <span className="mono text-[11.5px] text-slate-600">
                  {String(index + 1).padStart(2, '0')}
                </span>
              }
            >
              <ReportValue value={data[section.key]} />
            </Panel>
          ))}
        </div>
      )}
    </div>
  )
}
