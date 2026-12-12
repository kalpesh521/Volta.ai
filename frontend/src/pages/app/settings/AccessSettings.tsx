import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { useNavigate } from 'react-router'
import { authApi, type AccountDeletion } from '@/api/endpoints/auth'
import { errorMessage } from '@/api/errors'
import { useAppSelector } from '@/app/hooks'
import { Card } from '@/components/app/Card'
import { ConfirmDialog } from '@/components/app/ConfirmDialog'
import { Field, Input, PasswordInput } from '@/components/app/Field'
import { Skeleton, Spinner } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { DownloadIcon, TrashIcon } from '@/components/ui/icons'
import { Toggle } from '@/components/ui/Toggle'
import { selectUser } from '@/features/auth/authSlice'
import { useSession } from '@/features/auth/sessionContext'
import { chatSavingSwitch, deletionPayload } from '@/features/settings/account'
import {
  useHistorySettings,
  useMemory,
  useMemoryMutations,
  useUpdateHistorySettings,
} from '@/features/settings/queries'
import { saveBlob } from '@/lib/download'

type Pending = 'forget' | 'history' | null

function DeleteAccountDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const user = useAppSelector(selectUser)
  const { signOut } = useSession()
  const navigate = useNavigate()
  const [typed, setTyped] = useState('')
  const payload = user ? deletionPayload(user, typed) : null
  const remove = useMutation({
    mutationFn: (body: AccountDeletion) => authApi.deleteAccount(body),
    onSuccess: async () => {
      await signOut()
      navigate('/', { replace: true })
    },
  })
  const close = () => {
    if (remove.isPending) return
    setTyped('')
    remove.reset()
    onClose()
  }

  return (
    <ConfirmDialog
      open={open}
      title="Delete your account"
      confirmLabel="Delete my account"
      danger
      pending={remove.isPending}
      confirmDisabled={!payload}
      error={remove.isError ? errorMessage(remove.error, 'We couldn’t delete your account. Please try again.') : null}
      onConfirm={() => payload && remove.mutate(payload)}
      onCancel={close}
    >
      <div className="flex flex-col gap-4">
        <p>
          This permanently deletes your account, your homes and their setup, Suryaa’s memory, your conversations,
          documents, automations and recommendations, and signs you out everywhere. It can’t be undone.
        </p>
        {user?.has_password ? (
          <Field label="Your password">
            {(id) => (
              <PasswordInput id={id} autoComplete="current-password" value={typed} onChange={(e) => setTyped(e.target.value)} />
            )}
          </Field>
        ) : (
          <Field label={`Type ${user?.email ?? 'your email'} to confirm`}>
            {(id) => <Input id={id} autoComplete="off" value={typed} onChange={(e) => setTyped(e.target.value)} />}
          </Field>
        )}
      </div>
    </ConfirmDialog>
  )
}

function SaveChatsRow() {
  const settings = useHistorySettings()
  const update = useUpdateHistorySettings()
  const { checked, locked, serverOff } = chatSavingSwitch(settings.data, update.isPending)

  if (settings.isPending) return <Skeleton className="h-14 w-full" />
  if (settings.isError) {
    return (
      <div className="flex flex-col items-start gap-2" role="alert">
        <p className="text-[12px] text-danger-ink">
          {errorMessage(settings.error, 'We couldn’t load your chat history setting.')}
        </p>
        <Button size="xs" variant="subtle" onClick={() => void settings.refetch()}>
          Try again
        </Button>
      </div>
    )
  }

  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-start justify-between gap-4">
        <div className="flex flex-col gap-1">
          <p className="text-[13px] font-semibold text-ink">Save my Suryaa chats</p>
          <p className="text-[12px] text-ink-2">
            Saved chats appear in Suryaa’s conversation list. Personal details such as phone numbers and emails are
            hidden before saving. Kept for {settings.data.retention_days} days, then deleted.
          </p>
        </div>
        {/* A disabled fieldset disables the switch inside it natively. */}
        <fieldset disabled={locked} className="shrink-0 disabled:opacity-50" aria-busy={update.isPending}>
          <Toggle checked={checked} label="Save my Suryaa chats" onChange={(value) => update.mutate(value)} />
        </fieldset>
      </div>
      {serverOff ? (
        <p className="text-[12px] text-mute">Chat history is turned off on this server.</p>
      ) : (
        !checked && (
          <p className="text-[12px] text-mute">
            New chats won’t be saved. Chats already saved stay until they expire or you clear them.
          </p>
        )
      )}
      {update.isError && (
        <p role="alert" className="text-[12px] text-danger-ink">
          {errorMessage(update.error, 'We couldn’t change this setting. Please try again.')}
        </p>
      )}
    </div>
  )
}

export default function AccessSettings() {
  const { data: memory, isPending } = useMemory()
  const { remove, clear, clearHistory } = useMemoryMutations()
  const [confirming, setConfirming] = useState<Pending>(null)
  const [deleteOpen, setDeleteOpen] = useState(false)
  const exportData = useMutation({
    mutationFn: authApi.exportMyData,
    onSuccess: (blob) => saveBlob(blob, `volta-my-data-${new Date().toISOString().slice(0, 10)}.json`),
  })

  const confirmAction = confirming === 'forget' ? clear : clearHistory
  const runConfirmed = () =>
    confirmAction.mutate(undefined, { onSuccess: () => setConfirming(null) })

  return (
    <div className="flex flex-col gap-[14px]">
      <Card title="Who can see your data">
        <p className="text-[12px] text-ink-2">
          Your Volta account is just for you: only you can see your homes, readings, documents and conversations
          with Suryaa. Sharing access with family members or your installer isn’t available yet.
        </p>
      </Card>
      <Card
        title="What Suryaa remembers"
        action={
          memory?.items.length ? (
            <Button size="xs" variant="ghost" onClick={() => setConfirming('forget')} disabled={clear.isPending}>
              Forget everything
            </Button>
          ) : undefined
        }
      >
        {isPending ? (
          <Skeleton className="h-16 w-full" />
        ) : !memory?.items.length ? (
          <p className="text-[12px] text-mute">
            Nothing yet. Suryaa only remembers preferences you share with it.
          </p>
        ) : (
          <ul className="divide-y divide-line">
            {memory.items.map((item) => (
              <li key={item.id} className="flex items-center justify-between gap-3 py-2.5 text-[12px]">
                <span className="text-ink">“{item.text}”</span>
                <Button
                  size="xs"
                  variant="ghost"
                  aria-label="Forget this"
                  disabled={remove.isPending && remove.variables === item.id}
                  onClick={() => remove.mutate(item.id)}
                >
                  <TrashIcon size={14} />
                </Button>
              </li>
            ))}
          </ul>
        )}
        <p className="mt-3 text-[11px] text-mute">Memory is kept per home. This list is for the home you’re viewing.</p>
      </Card>
      <Card title="Data controls">
        <div className="flex flex-col gap-4">
          <SaveChatsRow />
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-[12px] text-ink-2">
              Download everything Volta stores about you: profile, homes and system setup, tariff, notification
              settings, Suryaa’s memory for all homes, conversations, documents, automations and recommendations.
            </p>
            <Button
              size="xs"
              variant="subtle"
              className="shrink-0"
              icon={exportData.isPending ? <Spinner className="size-3" /> : <DownloadIcon size={14} />}
              disabled={exportData.isPending}
              onClick={() => exportData.mutate()}
            >
              Download my data
            </Button>
          </div>
          {exportData.isError && (
            <p role="alert" className="text-[12px] text-danger-ink">
              {errorMessage(exportData.error, 'We couldn’t prepare your download. Please try again.')}
            </p>
          )}
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-[12px] text-ink-2">Delete all Suryaa conversations.</p>
            <Button
              size="xs"
              variant="subtle"
              className="shrink-0"
              onClick={() => setConfirming('history')}
              disabled={clearHistory.isPending}
            >
              Clear chat history
            </Button>
          </div>
          <div className="rounded-[12px] border border-danger/40 p-4">
            <p className="text-[13px] font-semibold text-danger-ink">Danger zone</p>
            <p className="mt-1 text-[12px] text-ink-2">
              Delete your account and everything stored with it. This can’t be undone.
            </p>
            <Button size="xs" variant="danger" className="mt-3" onClick={() => setDeleteOpen(true)}>
              Delete account
            </Button>
          </div>
        </div>
      </Card>
      <ConfirmDialog
        open={confirming !== null}
        title={confirming === 'forget' ? 'Forget everything?' : 'Clear chat history?'}
        confirmLabel={confirming === 'forget' ? 'Forget everything' : 'Clear history'}
        danger
        pending={confirmAction.isPending}
        error={confirmAction.isError ? errorMessage(confirmAction.error) : null}
        onConfirm={runConfirmed}
        onCancel={() => {
          confirmAction.reset()
          setConfirming(null)
        }}
      >
        {confirming === 'forget'
          ? 'Suryaa will forget every preference it remembers for this home. This can’t be undone.'
          : 'All your Suryaa conversations will be deleted. This can’t be undone.'}
      </ConfirmDialog>
      <DeleteAccountDialog open={deleteOpen} onClose={() => setDeleteOpen(false)} />
    </div>
  )
}
