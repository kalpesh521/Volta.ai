import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation } from '@tanstack/react-query'
import { useEffect } from 'react'
import { useForm, useWatch } from 'react-hook-form'
import { useSearchParams } from 'react-router'
import { SUPPORT_TOPICS, supportApi, type ContactReceipt, type SupportTopic } from '@/api/endpoints/support'
import { ApiError } from '@/api/errors'
import { useAppSelector } from '@/app/hooks'
import { Field, Input, Select, Textarea } from '@/components/app/Field'
import { Spinner } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { CheckIcon, ChevronDownIcon } from '@/components/ui/icons'
import { supportContent, type SupportCopy } from '@/content/support'
import { selectUser } from '@/features/auth/authSlice'
import { cn } from '@/lib/cn'
import { contactSchema, MESSAGE_MAX, SUBJECT_MAX, type ContactValues } from './schema'

const isTopic = (value: string | null): value is SupportTopic =>
  value !== null && (SUPPORT_TOPICS as readonly string[]).includes(value)

function submitErrorMessage(error: unknown, t: SupportCopy['form']): string {
  if (error instanceof ApiError) {
    if (error.status === 429) return t.rateLimited
    return error.message
  }
  return t.failed
}

/**
 * Contact form. The topic follows `?topic=` in the URL, so help-topic cards and links elsewhere
 * (for example `/contact?topic=installer`) can open the form pre-filled.
 */
export function ContactForm({ id }: { id?: string }) {
  const copy = supportContent
  const t = copy.form
  const user = useAppSelector(selectUser)
  const [params] = useSearchParams()
  const topicParam = params.get('topic')

  const {
    register,
    control,
    handleSubmit,
    reset,
    setValue,
    setFocus,
    formState: { errors },
  } = useForm<ContactValues>({
    resolver: zodResolver(contactSchema),
    defaultValues: {
      name: user?.name ?? '',
      email: user?.email ?? '',
      topic: isTopic(topicParam) ? topicParam : 'general',
      subject: '',
      message: '',
      website: '',
    },
  })

  useEffect(() => {
    if (!isTopic(topicParam)) return
    setValue('topic', topicParam, { shouldValidate: true })
  }, [topicParam, setValue])

  const send = useMutation<ContactReceipt, unknown, ContactValues>({
    mutationFn: (values) => supportApi.contact(contactSchema.parse(values)),
  })

  const messageLength = (useWatch({ control, name: 'message' }) ?? '').length

  if (send.isSuccess) {
    return (
      <SentConfirmation
        id={id}
        receipt={send.data}
        copy={copy.sent}
        email={send.variables.email}
        onReset={() => {
          reset({ ...send.variables, subject: '', message: '', website: '' })
          send.reset()
          requestAnimationFrame(() => setFocus('subject'))
        }}
      />
    )
  }

  return (
    <form
      id={id}
      onSubmit={handleSubmit((values) => send.mutate(values))}
      noValidate
      aria-labelledby={id ? `${id}-title` : undefined}
      className="flex flex-col gap-5"
    >
      <div>
        <h2
          id={id ? `${id}-title` : undefined}
          className="font-display text-[22px] font-semibold tracking-[-0.02em] text-ink"
        >
          {t.title}
        </h2>
        <p className="mt-1 text-[13px] text-ink-2">{t.intro}</p>
      </div>

      {send.isError && (
        <p
          role="alert"
          className="rounded-[10px] border border-danger/40 bg-danger/10 px-3.5 py-2.5 text-[13px] text-danger-ink"
        >
          {submitErrorMessage(send.error, t)}
        </p>
      )}

      <div className="grid gap-5 sm:grid-cols-2">
        <Field label={t.nameLabel} error={errors.name?.message}>
          {(fieldId, d) => (
            <Input
              id={fieldId}
              autoComplete="name"
              placeholder={t.namePlaceholder}
              className="h-11"
              aria-invalid={!!errors.name}
              aria-describedby={d}
              {...register('name')}
            />
          )}
        </Field>
        <Field label={t.emailLabel} error={errors.email?.message}>
          {(fieldId, d) => (
            <Input
              id={fieldId}
              type="email"
              autoComplete="email"
              placeholder={t.emailPlaceholder}
              className="h-11"
              aria-invalid={!!errors.email}
              aria-describedby={d}
              {...register('email')}
            />
          )}
        </Field>
      </div>

      <Field label={t.topicLabel} error={errors.topic?.message}>
        {(fieldId, d) => (
          <div className="relative">
            <Select
              id={fieldId}
              className="h-11"
              aria-invalid={!!errors.topic}
              aria-describedby={d}
              {...register('topic')}
            >
              {SUPPORT_TOPICS.map((topic) => (
                <option key={topic} value={topic}>
                  {copy.topicLabels[topic]}
                </option>
              ))}
            </Select>
            <ChevronDownIcon
              size={16}
              className="pointer-events-none absolute top-1/2 right-3.5 -translate-y-1/2 text-mute"
            />
          </div>
        )}
      </Field>

      <Field label={t.subjectLabel} error={errors.subject?.message}>
        {(fieldId, d) => (
          <Input
            id={fieldId}
            placeholder={t.subjectPlaceholder}
            maxLength={SUBJECT_MAX}
            className="h-11"
            aria-invalid={!!errors.subject}
            aria-describedby={d}
            {...register('subject')}
          />
        )}
      </Field>

      <Field
        label={t.messageLabel}
        error={errors.message?.message}
        hint={
          <span className="flex justify-between gap-4">
            <span
              className={cn('shrink-0 font-mono tabular-nums', messageLength > MESSAGE_MAX && 'text-danger-ink')}
            >
              {messageLength}/{MESSAGE_MAX}
            </span>
          </span>
        }
      >
        {(fieldId, d) => (
          <Textarea
            id={fieldId}
            rows={5}
            placeholder={t.messagePlaceholder}
            aria-invalid={!!errors.message}
            aria-describedby={d}
            {...register('message')}
          />
        )}
      </Field>

      {/* Honeypot: hidden from people and assistive tech; bots that fill it are dropped by the API. */}
      <div aria-hidden className="absolute -left-[9999px] h-px w-px overflow-hidden">
        <label>
          Website
          <input type="text" tabIndex={-1} autoComplete="off" {...register('website')} />
        </label>
      </div>

      <div className="flex flex-col-reverse items-stretch gap-3 sm:flex-row sm:items-center sm:justify-between">
        <Button
          type="submit"
          className="h-11 rounded-[10px] px-6"
          disabled={send.isPending}
          icon={send.isPending ? <Spinner /> : <span aria-hidden>→</span>}
        >
          {send.isPending ? t.sending : t.submit}
        </Button>
      </div>
    </form>
  )
}

function SentConfirmation({
  id,
  receipt,
  copy,
  email,
  onReset,
}: {
  id?: string
  receipt: ContactReceipt
  copy: SupportCopy['sent']
  email: string
  onReset: () => void
}) {
  return (
    <div id={id} role="status" className="flex flex-col items-start gap-5 py-4">
      <span className="grid size-12 place-items-center rounded-full bg-success/15 text-success-ink">
        <CheckIcon size={22} />
      </span>
      <div>
        <h2 className="font-display text-[24px] font-semibold tracking-[-0.02em] text-ink">{copy.title}</h2>
        <p className="mt-2 text-[14px] leading-relaxed text-ink-2">
          {copy.bodyBefore}
          <strong className="text-ink">{email}</strong>
          {copy.bodyAfter}
        </p>
      </div>
      <div className="w-full rounded-[14px] border border-line bg-surface-2/40 px-4 py-3">
        <p className="text-[11px] tracking-[0.08em] text-mute uppercase">{copy.referenceLabel}</p>
        <p className="mt-1 font-mono text-[20px] font-medium tracking-[0.06em] text-ink tabular-nums">
          {receipt.reference}
        </p>
        <p className="mt-1 text-[12px] text-mute">{copy.referenceHint}</p>
      </div>
      <Button variant="subtle" className="h-11 rounded-[10px]" onClick={onReset}>
        {copy.sendAnother}
      </Button>
    </div>
  )
}
