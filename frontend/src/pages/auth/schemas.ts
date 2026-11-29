import { z } from 'zod'
import { authContent, type AuthValidationCopy, type PasswordStrengthLabels } from '@/content/auth'

/** Schema factories take their validation messages; the ready-made schemas below use the copy in `authContent`. */

type EmailMessages = Pick<AuthValidationCopy, 'emailRequired' | 'emailInvalid'>

export const makeEmailSchema = (m: EmailMessages) =>
  z.string().trim().min(1, m.emailRequired).email(m.emailInvalid)

export const makePasswordSchema = (m: AuthValidationCopy) =>
  z.string().min(8, m.passwordTooShort).max(128, m.passwordTooLong)

export const makeLoginSchema = (m: AuthValidationCopy) =>
  z.object({
    email: makeEmailSchema(m),
    password: z.string().min(1, m.passwordRequired),
    remember: z.boolean(),
  })

export const makeRegisterSchema = (m: AuthValidationCopy) =>
  z.object({
    name: z.string().trim().min(1, m.nameRequired).max(100, m.nameTooLong),
    email: makeEmailSchema(m),
    password: makePasswordSchema(m),
    terms: z.literal(true, { error: m.termsRequired }),
  })

export const makeForgotSchema = (m: AuthValidationCopy) => z.object({ email: makeEmailSchema(m) })

export const makeResetSchema = (m: AuthValidationCopy) =>
  z
    .object({ password: makePasswordSchema(m), confirm: z.string() })
    .refine((data) => data.password === data.confirm, { message: m.passwordsMismatch, path: ['confirm'] })

export const makeLinkPasswordSchema = (m: AuthValidationCopy) =>
  z.object({ password: z.string().min(1, m.voltaPasswordRequired) })

export type LoginValues = z.infer<ReturnType<typeof makeLoginSchema>>
export type RegisterValues = z.input<ReturnType<typeof makeRegisterSchema>>
export type ForgotValues = z.infer<ReturnType<typeof makeForgotSchema>>
export type ResetValues = z.infer<ReturnType<typeof makeResetSchema>>
export type LinkPasswordValues = z.infer<ReturnType<typeof makeLinkPasswordSchema>>

const MESSAGES = authContent.validation

export const emailSchema = makeEmailSchema(MESSAGES)
export const passwordSchema = makePasswordSchema(MESSAGES)
export const loginSchema = makeLoginSchema(MESSAGES)
export const registerSchema = makeRegisterSchema(MESSAGES)
export const forgotSchema = makeForgotSchema(MESSAGES)
export const resetSchema = makeResetSchema(MESSAGES)
export const linkPasswordSchema = makeLinkPasswordSchema(MESSAGES)

export function passwordStrength(
  password: string,
  labels: PasswordStrengthLabels = authContent.passwordStrength,
) {
  let score = 0
  if (password.length >= 8) score++
  if (password.length >= 12) score++
  if (/[A-Z]/.test(password) && /[a-z]/.test(password)) score++
  if (/\d/.test(password)) score++
  if (/[^A-Za-z0-9]/.test(password)) score++
  const level = Math.min(4, score)
  return { level, label: labels[level]! }
}
