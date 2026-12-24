import type { ReactNode } from 'react'

interface PanelProps {
  title: string
  description?: string
  actions?: ReactNode
  children: ReactNode
  className?: string
  bodyClassName?: string
  /** Heading level for the panel title — keeps page outlines correct. */
  headingLevel?: 2 | 3 | 4
}

export function Panel({
  title,
  description,
  actions,
  children,
  className = '',
  bodyClassName = 'px-4 py-4',
  headingLevel = 2,
}: PanelProps) {
  const Heading = `h${headingLevel}` as 'h2' | 'h3' | 'h4'
  return (
    <section className={`panel flex flex-col ${className}`}>
      <div className="panel-header">
        <div className="min-w-0">
          <Heading className="truncate text-sm font-semibold text-slate-200">{title}</Heading>
          {description ? (
            <p className="mt-0.5 text-xs text-slate-500">{description}</p>
          ) : null}
        </div>
        {actions ? <div className="flex shrink-0 items-center gap-2">{actions}</div> : null}
      </div>
      <div className={bodyClassName}>{children}</div>
    </section>
  )
}
