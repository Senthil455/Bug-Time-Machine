interface JsonBlockProps {
  value: unknown
  label?: string
  className?: string
  maxHeight?: string
}

/** Monospace, scrollable JSON/text block for raw payloads. */
export function JsonBlock({ value, label = 'Payload', className = '', maxHeight }: JsonBlockProps) {
  const text =
    typeof value === 'string'
      ? value
      : value === undefined
        ? '—'
        : JSON.stringify(value, null, 2) ?? String(value)

  return (
    <pre
      className={`log-block ${className}`}
      style={maxHeight ? { maxHeight } : undefined}
      aria-label={label}
    >
      {text}
    </pre>
  )
}
