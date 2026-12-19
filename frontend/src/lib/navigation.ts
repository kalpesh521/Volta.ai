const DEFAULT_AFTER_LOGIN = '/app'

/**
 * Only same-origin paths are followed after sign-in. `//host` and `/\host` are protocol-relative in browsers,
 * so both are refused along with absolute URLs.
 */
export const safeNext = (next: string | null | undefined) =>
  next && next.startsWith('/') && !next.startsWith('//') && !next.startsWith('/\\')
    ? next
    : DEFAULT_AFTER_LOGIN

/** The sign-in URL that brings the user back to `returnTo` (path plus query, e.g. `/oauth/consent?request=r1`). */
export const loginPathFor = (returnTo: string) => `/login?next=${encodeURIComponent(returnTo)}`

/**
 * Google sign-in leaves the app and comes back on /auth/callback, which loses `?next=`. The return path is kept in
 * sessionStorage for that round trip (this tab only) and read once by the callback page.
 */
const RETURN_TO_KEY = 'volta-auth-return-to'

export function rememberReturnTo(next: string | null) {
  try {
    if (next && safeNext(next) === next) sessionStorage.setItem(RETURN_TO_KEY, next)
    else sessionStorage.removeItem(RETURN_TO_KEY)
  } catch {
    /* storage unavailable: the user lands on the default page instead */
  }
}

/** The remembered return path (validated), removed so it is used at most once. */
export function takeReturnTo(): string {
  try {
    const value = sessionStorage.getItem(RETURN_TO_KEY)
    sessionStorage.removeItem(RETURN_TO_KEY)
    return safeNext(value)
  } catch {
    return DEFAULT_AFTER_LOGIN
  }
}
