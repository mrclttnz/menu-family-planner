import i18n from './i18n'

/**
 * User-visible report of a failed action (#156). The error also goes to the console, but a family member
 * has no console: before this, a failed save or delete looked like nothing had happened. `ErrorToast`
 * (rendered once by App) listens and shows the message; the text of an API error is already localized.
 */
type Listener = (message: string | null) => void

const listeners = new Set<Listener>()

export function subscribeToErrors(listener: Listener): () => void {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

export function reportError(context: string, err: unknown): void {
  console.error(context, err)
  const detail = err instanceof Error ? err.message : ''
  const message = detail ? i18n.t('errors.action_failed_detail', { detail }) : i18n.t('errors.action_failed')
  listeners.forEach((l) => l(message))
}

/** Hides the message (sign-out, or the user closed it). */
export function clearReportedError(): void {
  listeners.forEach((l) => l(null))
}
