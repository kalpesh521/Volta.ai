import { useMutation } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { authApi, type User } from '@/api/endpoints/auth'
import { errorMessage } from '@/api/errors'
import { useAppDispatch, useAppSelector } from '@/app/hooks'
import { Badge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { Field, Input, PasswordInput } from '@/components/app/Field'
import { Skeleton, Spinner } from '@/components/app/States'
import { Button, ButtonLink } from '@/components/ui/Button'
import { EditIcon, HomeIcon, PlusIcon } from '@/components/ui/icons'
import { selectUser, tokenReceived, userUpdated } from '@/features/auth/authSlice'
import { ADD_HOME_PATH, homeLabel, homeSystemLabel } from '@/features/household/activeHome'
import { useHomesView, useSwitchHome } from '@/features/household/useHomesView'
import { useHomeMutations, useHomes, useOnboardingSummary } from '@/features/onboarding/queries'
import { NAME_MAX, nameError, PASSWORD_MAX, passwordChangeError } from '@/features/settings/account'
import { cn } from '@/lib/cn'

function Row({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4 border-b border-line py-3 text-[13px] last:border-0">
      <dt className="text-mute">{label}</dt>
      <dd className="text-right text-ink">{value}</dd>
    </div>
  )
}

function YourHomes() {
  const { homes, activeId, isPending, summaryFor } = useHomesView(true)
  const switchHome = useSwitchHome()
  const { setPrimary } = useHomeMutations()
  const pendingId = setPrimary.isPending ? setPrimary.variables : null

  return (
    <Card
      title="Your homes"
      action={
        <ButtonLink href={ADD_HOME_PATH} variant="subtle" size="xs" icon={<PlusIcon size={13} />}>
          Add another home
        </ButtonLink>
      }
    >
      {isPending ? (
        <Skeleton className="h-24 w-full" />
      ) : (
        <ul className="flex flex-col">
          {homes.map((home) => {
            const current = home.household_id === activeId
            const label = homeLabel(home, homes)
            return (
              <li
                key={home.household_id}
                aria-current={current ? 'true' : undefined}
                className="flex flex-col gap-3 border-b border-line py-3 last:border-0 sm:flex-row sm:items-center"
              >
                <div className="flex min-w-0 flex-1 items-center gap-3">
                  <span
                    aria-hidden
                    className={cn(
                      'grid size-9 shrink-0 place-items-center rounded-[10px] border',
                      current ? 'border-volta/40 bg-volta/10 text-accent-ink' : 'border-line text-mute',
                    )}
                  >
                    <HomeIcon size={16} />
                  </span>
                  <div className="min-w-0">
                    <p className="flex flex-wrap items-center gap-1.5 text-[13px] text-ink">
                      <span className="truncate">{label}</span>
                      {home.is_primary && <Badge tone="orange">Primary</Badge>}
                      {!home.is_complete && <Badge tone="yellow">Not set up</Badge>}
                      {current && <Badge>Viewing</Badge>}
                    </p>
                    <p className="truncate text-[11px] text-mute">
                      {homeSystemLabel(home, summaryFor(home))}
                      {home.location && home.location !== label ? ` · ${home.location}` : ''}
                    </p>
                  </div>
                </div>
                <div className="flex shrink-0 gap-2 pl-12 sm:pl-0">
                  {!home.is_primary && (
                    <Button
                      variant="ghost"
                      size="xs"
                      disabled={!home.is_complete || setPrimary.isPending}
                      title={home.is_complete ? undefined : 'Finish setting up this home first'}
                      onClick={() => setPrimary.mutate(home.household_id)}
                      icon={pendingId === home.household_id ? <Spinner className="size-3" /> : undefined}
                      aria-label={`Make ${label} your primary home`}
                    >
                      Make primary
                    </Button>
                  )}
                  {(!current || !home.is_complete) && (
                    <Button
                      variant="subtle"
                      size="xs"
                      onClick={() => switchHome(home, homes)}
                      aria-label={home.is_complete ? `Switch to ${label}` : `Continue setting up ${label}`}
                    >
                      {home.is_complete ? 'Switch to' : 'Continue setup'}
                    </Button>
                  )}
                </div>
              </li>
            )
          })}
        </ul>
      )}
      {setPrimary.isError && (
        <p role="alert" className="mt-3 text-[12px] text-danger-ink">
          {errorMessage(setPrimary.error, 'We couldn’t change your primary home. Please try again.')}
        </p>
      )}
      <p className="mt-3 text-[11px] text-mute">
        Your primary home opens by default, for example when you sign in on a new device.
      </p>
    </Card>
  )
}

function NameEditor({ user, onDone }: { user: User; onDone: () => void }) {
  const dispatch = useAppDispatch()
  const [name, setName] = useState(user.name)
  const [touched, setTouched] = useState(false)
  const save = useMutation({
    mutationFn: (next: string) => authApi.updateProfile({ name: next.trim() }),
    onSuccess: (updated) => {
      dispatch(userUpdated(updated))
      onDone()
    },
  })
  const error = touched ? nameError(name) : null

  const submit = (event: FormEvent) => {
    event.preventDefault()
    setTouched(true)
    if (nameError(name) === null) save.mutate(name)
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-3 py-3" noValidate>
      <Field label="Name" error={error ?? undefined}>
        {(id, describedBy) => (
          <Input
            id={id}
            value={name}
            maxLength={NAME_MAX}
            autoComplete="name"
            aria-invalid={!!error}
            aria-describedby={describedBy}
            onChange={(e) => setName(e.target.value)}
            autoFocus
          />
        )}
      </Field>
      {save.isError && (
        <p role="alert" className="text-[12px] text-danger-ink">
          {errorMessage(save.error, 'We couldn’t save your name. Please try again.')}
        </p>
      )}
      <div className="flex gap-2">
        <Button type="submit" size="xs" disabled={save.isPending} icon={save.isPending ? <Spinner className="size-3" /> : undefined}>
          Save
        </Button>
        <Button size="xs" variant="ghost" disabled={save.isPending} onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  )
}

const EMPTY_PASSWORDS = { current: '', next: '', confirm: '' }

function PasswordCard({ user }: { user: User }) {
  const dispatch = useAppDispatch()
  const [open, setOpen] = useState(false)
  const [form, setForm] = useState(EMPTY_PASSWORDS)
  const [touched, setTouched] = useState(false)
  const [done, setDone] = useState(false)
  const change = useMutation({
    mutationFn: () => authApi.changePassword({ current_password: form.current, new_password: form.next }),
    onSuccess: ({ access_token }) => {
      dispatch(tokenReceived(access_token))
      setForm(EMPTY_PASSWORDS)
      setTouched(false)
      setOpen(false)
      setDone(true)
    },
  })
  const error = touched ? passwordChangeError(form) : null
  const set = (key: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setForm((prev) => ({ ...prev, [key]: e.target.value }))

  if (!user.has_password)
    return (
      <Card title="Password">
        <p className="text-[12px] text-ink-2">
          You sign in with Google, so there is no Volta password to change. To add one, sign out and use
          “Forgot password” on the sign-in page with your email.
        </p>
      </Card>
    )

  const submit = (event: FormEvent) => {
    event.preventDefault()
    setTouched(true)
    if (passwordChangeError(form) === null) change.mutate()
  }

  return (
    <Card
      title="Password"
      action={
        !open && (
          <Button size="xs" variant="subtle" onClick={() => (setOpen(true), setDone(false))}>
            Change password
          </Button>
        )
      }
    >
      {!open ? (
        <p className="text-[12px] text-ink-2">
          {done
            ? 'Password changed. You’ve been signed out everywhere else.'
            : 'Changing your password signs you out on every other device.'}
        </p>
      ) : (
        <form onSubmit={submit} className="flex flex-col gap-3" noValidate>
          <Field label="Current password">
            {(id) => (
              <PasswordInput id={id} autoComplete="current-password" value={form.current} onChange={set('current')} maxLength={PASSWORD_MAX} />
            )}
          </Field>
          <Field label="New password" hint="At least 8 characters.">
            {(id, describedBy) => (
              <PasswordInput id={id} autoComplete="new-password" value={form.next} onChange={set('next')} aria-describedby={describedBy} maxLength={PASSWORD_MAX} />
            )}
          </Field>
          <Field label="Confirm new password">
            {(id) => (
              <PasswordInput id={id} autoComplete="new-password" value={form.confirm} onChange={set('confirm')} maxLength={PASSWORD_MAX} />
            )}
          </Field>
          {(error || change.isError) && (
            <p role="alert" className="text-[12px] text-danger-ink">
              {error ?? errorMessage(change.error, 'We couldn’t change your password. Please try again.')}
            </p>
          )}
          <div className="flex gap-2">
            <Button type="submit" size="xs" disabled={change.isPending} icon={change.isPending ? <Spinner className="size-3" /> : undefined}>
              Change password
            </Button>
            <Button
              size="xs"
              variant="ghost"
              disabled={change.isPending}
              onClick={() => (setOpen(false), setForm(EMPTY_PASSWORDS), setTouched(false))}
            >
              Cancel
            </Button>
          </div>
        </form>
      )}
    </Card>
  )
}

export default function ProfileSettings() {
  const user = useAppSelector(selectUser)
  const [editing, setEditing] = useState(false)
  const { data: summary, isPending } = useOnboardingSummary()
  const { data: homes } = useHomes()
  const system = summary?.system
  return (
    <div className="flex flex-col gap-[14px]">
      <div className="grid gap-[14px] xl:grid-cols-2">
        <Card
          title="Profile details"
          action={
            user?.email_verified ? (
              <Badge tone="green">Verified</Badge>
            ) : (
              <Link to="/verify-email" className="text-[11px] text-accent-ink">
                Verify email
              </Link>
            )
          }
        >
          {editing && user ? (
            <NameEditor user={user} onDone={() => setEditing(false)} />
          ) : (
            <dl>
              <Row
                label="Name"
                value={
                  <span className="inline-flex items-center gap-2">
                    {user?.name}
                    {user && (
                      <Button size="xs" variant="ghost" aria-label="Edit name" onClick={() => setEditing(true)}>
                        <EditIcon size={14} />
                      </Button>
                    )}
                  </span>
                }
              />
              <Row label="Email" value={user?.email} />
              <Row
                label="Member since"
                value={
                  user
                    ? new Date(user.created_at).toLocaleDateString('en-IN', { month: 'short', year: 'numeric' })
                    : '—'
                }
              />
            </dl>
          )}
        </Card>
        <Card title="Current home">
          {isPending ? (
            <Skeleton className="h-40 w-full" />
          ) : (
            <dl>
              <Row label="Location" value={system?.location ?? '—'} />
              <Row
                label="System"
                value={system ? `${system.inverter_capacity_kw} kW ${system.system_type}` : '—'}
              />
              <Row label="Inverter" value={system?.inverter_brand} />
              <Row label="Panels" value={system ? `${system.panel_qty} × ${system.panel_type}` : '—'} />
              <Row
                label="Battery"
                value={
                  summary?.battery
                    ? `${summary.battery.battery_capacity_kwh} kWh · ${summary.battery.reserve_pct}% reserve`
                    : 'None'
                }
              />
              {homes && <Row label="Homes on account" value={homes.homes.length} />}
            </dl>
          )}
        </Card>
      </div>
      {user && <PasswordCard user={user} />}
      <YourHomes />
      <Card title="Re-run system setup">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-[12px] text-ink-2">
            Changed your battery or added panels? Review your setup and Volta recalculates everything.
          </p>
          <Link
            to="/onboarding/review"
            className="inline-flex h-9 shrink-0 items-center rounded-[9px] border border-line px-3 text-[12px] text-ink hover:border-line-strong"
          >
            Review onboarding →
          </Link>
        </div>
      </Card>
    </div>
  )
}
