import { GitBranch } from 'lucide-react'
import { EmptyState, ErrorState, LoadingState } from '../states'
import { Pagination } from '../Pagination'
import { useCommits } from '../../api/queries'
import { formatDateTime } from '../../lib/format'
import { useClientPagination } from '../../lib/useClientPagination'

const MAX_FILES_SHOWN = 3

export function CommitsTable({ investigationId }: { investigationId: string | undefined }) {
  const commits = useCommits(investigationId)
  const items = commits.data?.items ?? []
  const pagination = useClientPagination(items, 10)

  if (commits.isLoading) return <LoadingState label="Loading commits…" />
  if (commits.isError) {
    return <ErrorState error={commits.error} onRetry={() => void commits.refetch()} />
  }

  if (items.length === 0) {
    return (
      <EmptyState
        icon={GitBranch}
        title="No commits analysed yet"
        description="Commit correlation results appear once the agent inspects the repository."
      />
    )
  }

  return (
    <div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[720px] border-collapse text-left text-sm">
          <thead>
            <tr className="border-b border-line text-[11.5px] uppercase tracking-wider text-slate-500">
              <th scope="col" className="px-3 py-2 font-medium">
                Commit
              </th>
              <th scope="col" className="px-3 py-2 font-medium">
                Author
              </th>
              <th scope="col" className="px-3 py-2 font-medium">
                Authored
              </th>
              <th scope="col" className="px-3 py-2 font-medium">
                Subject
              </th>
              <th scope="col" className="px-3 py-2 text-right font-medium">
                + / −
              </th>
            </tr>
          </thead>
          <tbody>
            {pagination.pageItems.map((commit) => (
              <tr key={commit.sha} className="border-b border-line/70 align-top last:border-0">
                <td className="px-3 py-3">
                  <span className="mono text-sky-400" title={commit.sha}>
                    {commit.short_sha}
                  </span>
                  {commit.is_last_known_working || commit.is_first_known_failing ? (
                    <span className="mt-1.5 flex flex-wrap gap-1.5">
                      {commit.is_last_known_working ? (
                        <span className="chip border-emerald-800 bg-emerald-950/60 text-emerald-300">
                          last working
                        </span>
                      ) : null}
                      {commit.is_first_known_failing ? (
                        <span className="chip border-red-800 bg-red-950/60 text-red-300">
                          first failing
                        </span>
                      ) : null}
                    </span>
                  ) : null}
                </td>
                <td className="px-3 py-3 text-slate-400">{commit.author}</td>
                <td className="mono px-3 py-3 text-[11.5px] text-slate-500">
                  {formatDateTime(commit.authored_at)}
                </td>
                <td className="px-3 py-3">
                  <p className="text-slate-300">{commit.subject}</p>
                  <ul className="mono mt-1.5 space-y-0.5 text-[11.5px] text-slate-600">
                    {commit.files_changed.slice(0, MAX_FILES_SHOWN).map((file) => (
                      <li key={file} className="truncate" title={file}>
                        {file}
                      </li>
                    ))}
                    {commit.files_changed.length > MAX_FILES_SHOWN ? (
                      <li>+{commit.files_changed.length - MAX_FILES_SHOWN} more files</li>
                    ) : null}
                  </ul>
                </td>
                <td className="whitespace-nowrap px-3 py-3 text-right">
                  <span className="mono text-emerald-400">+{commit.insertions}</span>{' '}
                  <span className="mono text-red-400">−{commit.deletions}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Pagination
        page={pagination.page}
        pageCount={pagination.pageCount}
        total={pagination.total}
        onChange={pagination.setPage}
        noun="commits"
      />
    </div>
  )
}
