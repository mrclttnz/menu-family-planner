interface CompatibilityStatusProps {
  status: 'warning' | 'hit' | 'ok'
  message: string
}

// Signature detail of the UI: a small status dot that tells at a glance whether a dish fits the diners at the table.
const DOT_CLASS: Record<CompatibilityStatusProps['status'], string> = {
  warning: 'bg-amber-500',
  hit: 'bg-emerald-500',
  ok: 'bg-slate-400',
}

const TEXT_CLASS: Record<CompatibilityStatusProps['status'], string> = {
  warning: 'text-amber-800',
  hit: 'text-emerald-800',
  ok: 'text-slate-600',
}

export function CompatibilityStatus({ status, message }: CompatibilityStatusProps) {
  return (
    <div
      data-testid="compatibility-status"
      data-status={status}
      className={`flex items-center gap-2 text-xs ${TEXT_CLASS[status]}`}
    >
      <span aria-hidden="true" className={`w-2 h-2 rounded-full flex-shrink-0 ${DOT_CLASS[status]}`} />
      <span>{message}</span>
    </div>
  )
}
