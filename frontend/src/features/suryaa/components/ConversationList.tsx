import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { assistantApi, type Conversation } from '@/api/endpoints/assistant'
import { errorMessage } from '@/api/errors'
import { qk } from '@/api/queryKeys'
import { useAppDispatch, useAppSelector } from '@/app/hooks'
import { Card } from '@/components/app/Card'
import { Modal } from '@/components/app/Modal'
import { Skeleton } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { TrashIcon } from '@/components/ui/icons'
import { cn } from '@/lib/cn'
import { conversationsForHome, messagesToTurns, relativeWhen, savingIsOff } from '../history'
import { isHistoryDisabled, useConversations, useDeleteConversation } from '../queries'
import { abortInFlightAsks, conversationLoaded, newConversation, selectConversationId } from '../suryaaSlice'

/**
 * The stored conversations of the active home, newest first. Clicking one loads its turns and the next question
 * continues it (its id is sent with the ask). When the server keeps no history, says so plainly instead of a list.
 */
export function ConversationList({ householdId }: { householdId: string | null }) {
  const dispatch = useAppDispatch()
  const queryClient = useQueryClient()
  const active = useAppSelector(selectConversationId)
  const { data, error, isPending, refetch } = useConversations()
  const [opening, setOpening] = useState<string | null>(null)
  const [openError, setOpenError] = useState<string | null>(null)
  const [confirm, setConfirm] = useState<Conversation | null>(null)

  const remove = useDeleteConversation()
  const removeConversation = (id: string) =>
    remove.mutate(id, {
      onSuccess: () => {
        if (id === active) dispatch(newConversation())
        setConfirm(null)
      },
    })

  const open = async (conversation: Conversation) => {
    if (opening) return
    setOpening(conversation.id)
    setOpenError(null)
    try {
      const { messages } = await queryClient.fetchQuery({
        queryKey: qk.conversation(conversation.id),
        queryFn: () => assistantApi.messages(conversation.id),
        staleTime: 0,
      })
      abortInFlightAsks()
      dispatch(
        conversationLoaded({
          id: conversation.id,
          turns: messagesToTurns(conversation.id, conversation.household_id, messages),
        }),
      )
    } catch (err) {
      setOpenError(errorMessage(err, 'That conversation could not be opened.'))
    } finally {
      setOpening(null)
    }
  }

  const disabled = isHistoryDisabled(error)
  const conversations = data ? conversationsForHome(data.conversations, householdId) : []

  let body
  if (disabled) {
    body = (
      <p className="text-[12px] text-ink-2">
        Chat history is turned off, so conversations aren’t saved after you leave.
      </p>
    )
  } else if (isPending) {
    body = (
      <div className="flex flex-col gap-2" aria-label="Loading conversations">
        <Skeleton className="h-10 w-full" />
        <Skeleton className="h-10 w-full" />
        <Skeleton className="h-10 w-3/4" />
      </div>
    )
  } else if (error) {
    body = (
      <div className="flex flex-col items-start gap-2" role="alert">
        <p className="text-[12px] text-ink-2">{errorMessage(error, 'Conversations could not be loaded.')}</p>
        <Button size="xs" variant="subtle" onClick={() => void refetch()}>
          Try again
        </Button>
      </div>
    )
  } else if (!conversations.length) {
    body = (
      <p className="text-[12px] text-mute">
        No saved conversations yet. Ask a question and it will appear here after Suryaa answers.
      </p>
    )
  } else {
    body = (
      <ul className="-mx-1.5 flex max-h-[360px] flex-col gap-0.5 overflow-y-auto px-1.5">
        {conversations.map((c) => (
          <li key={c.id} className="group relative">
            <button
              type="button"
              onClick={() => void open(c)}
              aria-current={active === c.id ? 'true' : undefined}
              aria-busy={opening === c.id}
              className={cn(
                'flex w-full flex-col gap-0.5 rounded-[10px] py-2 pr-9 pl-3 text-left transition-colors',
                active === c.id ? 'bg-volta/12 text-ink' : 'text-ink-2 hover:bg-surface-2',
                opening === c.id && 'opacity-60',
              )}
            >
              <span className="line-clamp-2 text-[12px] leading-snug break-words">
                {c.title || 'Untitled conversation'}
              </span>
              <span className="text-[10px] text-mute">
                {opening === c.id ? 'Opening…' : relativeWhen(c.last_active_at)}
              </span>
            </button>
            <button
              type="button"
              onClick={() => setConfirm(c)}
              aria-label={`Delete conversation “${c.title}”`}
              className="absolute top-1.5 right-1 grid size-8 place-items-center rounded-full text-mute opacity-100 hover:bg-danger/10 hover:text-danger-ink focus-visible:opacity-100 lg:opacity-0 lg:group-focus-within:opacity-100 lg:group-hover:opacity-100"
            >
              <TrashIcon size={13} />
            </button>
          </li>
        ))}
      </ul>
    )
  }

  return (
    <Card title="Conversations">
      {body}
      {openError && (
        <p role="alert" className="mt-2 text-[11px] text-danger-ink">
          {openError}
        </p>
      )}
      {data && !disabled && conversations.length > 0 && (
        <p className="mt-3 text-[10px] text-mute">Kept for {data.retention_days} days, then deleted.</p>
      )}
      {!disabled && savingIsOff(data) && (
        <p className="mt-2 text-[11px] text-ink-2">
          Saving is off, so new chats aren’t added here.{' '}
          <Link to="/app/settings/access" className="text-accent-ink underline-offset-2 hover:underline">
            Turn on
          </Link>
        </p>
      )}
      <Modal open={confirm !== null} onClose={() => setConfirm(null)} title="Delete conversation">
        <div className="flex flex-col gap-4 p-5">
          <p className="text-[13px] text-ink-2">
            Delete “<span className="text-ink">{confirm?.title}</span>”? This removes it for good.
          </p>
          {remove.isError && <p className="text-[12px] text-danger-ink">{errorMessage(remove.error)}</p>}
          <div className="flex justify-end gap-2">
            <Button size="sm" variant="subtle" onClick={() => setConfirm(null)}>
              Cancel
            </Button>
            <Button
              size="sm"
              variant="danger"
              disabled={remove.isPending}
              onClick={() => confirm && removeConversation(confirm.id)}
            >
              {remove.isPending ? 'Deleting…' : 'Delete'}
            </Button>
          </div>
        </div>
      </Modal>
    </Card>
  )
}
