import { z } from 'zod'
import { SUPPORT_TOPICS } from '@/api/endpoints/support'
import { supportContent, type ContactValidationCopy } from '@/content/support'
import { makeEmailSchema } from '@/pages/auth/schemas'

/** Mirrors the limits of `ContactRequest` in backend/app/modules/support/schemas.py. */
export const NAME_MAX = 100
export const SUBJECT_MAX = 150
export const MESSAGE_MIN = 20
export const MESSAGE_MAX = 5000

const fill = (message: string, limits: { min?: number; max?: number }) =>
  message.replace('{min}', String(limits.min)).replace('{max}', String(limits.max))

/** Builds the contact schema with its validation messages (see `supportContent.validation`). */
export const makeContactSchema = (m: ContactValidationCopy) =>
  z.object({
    name: z
      .string()
      .trim()
      .min(2, m.nameRequired)
      .max(NAME_MAX, fill(m.nameTooLong, { max: NAME_MAX })),
    email: makeEmailSchema(m),
    topic: z.enum(SUPPORT_TOPICS, { message: m.topicRequired }),
    subject: z
      .string()
      .trim()
      .min(3, m.subjectRequired)
      .max(SUBJECT_MAX, fill(m.subjectTooLong, { max: SUBJECT_MAX })),
    message: z
      .string()
      .trim()
      .min(MESSAGE_MIN, fill(m.messageTooShort, { min: MESSAGE_MIN }))
      .max(MESSAGE_MAX, fill(m.messageTooLong, { max: MESSAGE_MAX })),
    website: z.string(),
  })

/** English schema for non-React callers. */
export const contactSchema = makeContactSchema(supportContent.validation)

export type ContactValues = z.input<typeof contactSchema>
