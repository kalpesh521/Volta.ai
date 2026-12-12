import { useId, useState } from 'react'
import { Link } from 'react-router'
import type { MemoryItem } from '@/api/endpoints/assistant'
import { ApiError, errorMessage } from '@/api/errors'
import { Card } from '@/components/app/Card'
import { Modal } from '@/components/app/Modal'
import { Skeleton } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { EditIcon, TrashIcon } from '@/components/ui/icons'
import { useMemory, useMemoryMutations } from '@/features/settings/queries'
import { cn } from '@/lib/cn'

const DEFAULT_MAX_CHARS = 200
const field =
  'h-9 w-full min-w-0 rounded-[9px] border border-line bg-field px-3 text-[12px] text-ink placeholder:text-mute focus:border-volta/60 focus:outline-none'

function PreferenceRow({ item, maxChars }: { item: MemoryItem; maxChars: number }) {
  const { update, remove } = useMemoryMutations()
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(item.text)
  const removing = remove.isPending && remove.variables === item.id

  if (editing) {
    const save = () => {
      const text = draft.trim()
      if (!text || text === item.text) return setEditing(false)
      update.mutate({ id: item.id, text }, { onSuccess: () => setEditing(false) })
    }
    return (
      <li className="flex flex-col gap-1.5 py-2">
        <form
          onSubmit={(event) => {
            event.preventDefault()
            save()
          }}
          className="flex flex-col gap-1.5"
        >
          <input
            value={draft}
            maxLength={maxChars}
            autoFocus
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={(event) => event.key === 'Escape' && setEditing(false)}
            aria-label="Edit preference"
            className={field}
          />
          <div className="flex gap-1.5">
            <Button type="submit" size="xs" variant="subtle" disabled={update.isPending || !draft.trim()}>
              {update.isPending ? 'Saving…' : 'Save'}
            </Button>
            <Button size="xs" variant="ghost" onClick={() => setEditing(false)}>
              Cancel
            </Button>
          </div>
        </form>
        {update.isError && <p className="text-[11px] text-danger-ink">{errorMessage(update.error)}</p>}
      </li>
    )
  }

  return (
    <li className={cn('flex items-start gap-1 py-1.5', removing && 'opacity-50')}>
      <p className="min-w-0 flex-1 pt-1.5 text-[12px] leading-snug break-words text-ink">{item.text}</p>
      <button
        type="button"
        onClick={() => {
          setDraft(item.text)
          setEditing(true)
        }}
        aria-label={`Edit “${item.text}”`}
        className="grid size-8 shrink-0 place-items-center rounded-full text-mute hover:bg-surface-2 hover:text-ink"
      >
        <EditIcon size={13} />
      </button>
      <button
        type="button"
        disabled={removing}
        onClick={() => remove.mutate(item.id)}
        aria-label={`Forget “${item.text}”`}
        className="grid size-8 shrink-0 place-items-center rounded-full text-mute hover:bg-danger/10 hover:text-danger-ink"
      >
        <TrashIcon size={13} />
      </button>
    </li>
  )
}

function AddPreference({ maxChars, full }: { maxChars: number; full: boolean }) {
  const { add } = useMemoryMutations()
  const [text, setText] = useState('')
  const [note, setNote] = useState<string | null>(null)
  const inputId = useId()

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        const value = text.trim()
        if (!value || add.isPending) return
        setNote(null)
        add.mutate(value, {
          onSuccess: (saved) => {
            setText('')
            if (!saved.created) setNote('Suryaa already remembers that.')
            else if (saved.masked.length) setNote('Personal details were hidden before saving.')
          },
        })
      }}
      className="flex flex-col gap-1.5"
    >
      <label htmlFor={inputId} className="text-[11px] font-medium text-ink-2">
        Add a preference
      </label>
      <div className="flex flex-wrap gap-1.5">
        <input
          id={inputId}
          value={text}
          maxLength={maxChars}
          disabled={full}
          onChange={(event) => setText(event.target.value)}
          placeholder={full ? 'Limit reached' : 'e.g. Laundry before 10 am'}
          className={cn(field, 'w-auto min-w-[180px] flex-1')}
        />
        <Button
          type="submit"
          size="xs"
          variant="subtle"
          className="h-9"
          disabled={full || add.isPending || !text.trim()}
        >
          {add.isPending ? 'Saving…' : 'Add'}
        </Button>
      </div>
      {add.isError && (
        <p role="alert" className="text-[11px] text-danger-ink">
          {errorMessage(add.error)}
        </p>
      )}
      {note && <p className="text-[11px] text-mute">{note}</p>}
    </form>
  )
}

/**
 * "Your preferences" = Suryaa's long-term memory for the active home: facts the user told it ("remember that ...", or
 * added here) that it uses to tailor answers. The user can add, edit and forget items.
 */
export function PreferencesCard() {
  const { data, isPending, error, refetch } = useMemory()
  const { clear } = useMemoryMutations()
  const [confirmClear, setConfirmClear] = useState(false)
  const maxChars = data?.item_max_chars ?? DEFAULT_MAX_CHARS
  const items = data?.items ?? []

  let body
  if (isPending) {
    body = <Skeleton className="h-16 w-full" />
  } else if (error) {
    const noHome = error instanceof ApiError && error.status === 404
    body = noHome ? (
      <p className="text-[12px] text-mute">Finish setting up this home to save preferences.</p>
    ) : (
      <div className="flex flex-col items-start gap-2" role="alert">
        <p className="text-[12px] text-ink-2">{errorMessage(error, 'Preferences could not be loaded.')}</p>
        <Button size="xs" variant="subtle" onClick={() => void refetch()}>
          Try again
        </Button>
      </div>
    )
  } else {
    body = (
      <div className="flex flex-col gap-3">
        {items.length ? (
          <ul className="-mr-1.5 flex flex-col divide-y divide-line" aria-label="Saved preferences">
            {items.map((item) => (
              <PreferenceRow key={`${item.id}:${item.updated_at}`} item={item} maxChars={maxChars} />
            ))}
          </ul>
        ) : (
          <p className="rounded-[10px] border border-dashed border-line px-3 py-2.5 text-[11px] text-mute">
            Nothing saved yet. Add one below, or tell Suryaa in the chat: “Remember that I run the pump after
            11 am.”
          </p>
        )}
        <AddPreference maxChars={maxChars} full={!!data && items.length >= data.max_items} />
      </div>
    )
  }

  return (
    <Card
      title="Your preferences"
      action={
        items.length > 0 ? (
          <Button
            size="xs"
            variant="ghost"
            className="h-7 px-2 text-[11px]"
            onClick={() => setConfirmClear(true)}
          >
            Forget all
          </Button>
        ) : undefined
      }
    >
      <p className="mb-3 text-[11px] leading-relaxed text-ink-2">
        Things you’ve told Suryaa to remember about this home, used to tailor its answers. You decide what
        stays: edit or remove anything.
      </p>
      {body}
      <Link
        to="/app/settings/access"
        className="mt-3 inline-block text-[11px] text-accent-ink underline-offset-2 hover:underline"
      >
        Privacy and data settings
      </Link>
      <Modal open={confirmClear} onClose={() => setConfirmClear(false)} title="Forget all preferences">
        <div className="flex flex-col gap-4 p-5">
          <p className="text-[13px] text-ink-2">
            Suryaa will forget all {items.length} preferences saved for this home. This can’t be undone.
          </p>
          {clear.isError && <p className="text-[12px] text-danger-ink">{errorMessage(clear.error)}</p>}
          <div className="flex justify-end gap-2">
            <Button size="sm" variant="subtle" onClick={() => setConfirmClear(false)}>
              Cancel
            </Button>
            <Button
              size="sm"
              variant="danger"
              disabled={clear.isPending}
              onClick={() => clear.mutate(undefined, { onSuccess: () => setConfirmClear(false) })}
            >
              {clear.isPending ? 'Forgetting…' : 'Forget all'}
            </Button>
          </div>
        </div>
      </Modal>
    </Card>
  )
}
