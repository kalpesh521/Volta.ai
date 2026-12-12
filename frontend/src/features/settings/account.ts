/** Pure validation for the account forms in Settings (profile name, password change, account deletion). */

export const NAME_MAX = 100
export const PASSWORD_MIN = 8
export const PASSWORD_MAX = 128

/** An error message for the display name, or null when it can be saved. */
export function nameError(name: string): string | null {
  const trimmed = name.trim()
  if (!trimmed) return 'Enter your name.'
  if (trimmed.length > NAME_MAX) return `Keep it under ${NAME_MAX} characters.`
  return null
}

export type PasswordForm = { current: string; next: string; confirm: string }

/** An error message for the password change form, or null when it can be sent. */
export function passwordChangeError({ current, next, confirm }: PasswordForm): string | null {
  if (!current) return 'Enter your current password.'
  if (next.length < PASSWORD_MIN) return `Your new password needs at least ${PASSWORD_MIN} characters.`
  if (next.length > PASSWORD_MAX) return `Keep your new password under ${PASSWORD_MAX} characters.`
  if (next === current) return 'Choose a password different from your current one.'
  if (next !== confirm) return 'The new passwords don’t match.'
  return null
}

/**
 * The re-authentication the server needs to delete the account, or null while the
 * form is not complete: the password for a password account, otherwise the
 * account email typed out (case and surrounding spaces ignored).
 */
export function deletionPayload(
  user: { email: string; has_password: boolean },
  typed: string,
): { password: string } | { confirm_email: string } | null {
  if (user.has_password) return typed ? { password: typed } : null
  return typed.trim().toLowerCase() === user.email.toLowerCase() ? { confirm_email: typed.trim() } : null
}

/**
 * How the "Save my Suryaa chats" switch should look. When the server keeps no history at all the switch shows off and
 * cannot be changed; while a change is saving it is locked too.
 */
export function chatSavingSwitch(
  settings: { save_chats: boolean; available: boolean } | undefined,
  saving: boolean,
): { checked: boolean; locked: boolean; serverOff: boolean } {
  const serverOff = settings ? !settings.available : false
  return {
    checked: !!settings && settings.available && settings.save_chats,
    locked: !settings || serverOff || saving,
    serverOff,
  }
}
