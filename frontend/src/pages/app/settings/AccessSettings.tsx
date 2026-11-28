import { useState } from 'react'
import { assistantApi } from '@/api/endpoints/assistant'
import { errorMessage } from '@/api/errors'
import { useAppSelector } from '@/app/hooks'
import { Badge, SampleBadge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { Input } from '@/components/app/Field'
import { Modal } from '@/components/app/Modal'
import { Skeleton } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { CheckIcon, CloseIcon, DownloadIcon, TrashIcon } from '@/components/ui/icons'
import { selectUser } from '@/features/auth/authSlice'
import { useMemory, useMemoryMutations } from '@/features/settings/queries'
import { saveBlob } from '@/lib/download'
import { SAMPLE } from '@/mocks'

const CAN_SEE = ['System health', 'Inverter details and faults', 'Warnings and sensor status']
const CANNOT_SEE = ['Chats with Suryaa', 'Your preferences', 'Bills and documents']

export default function AccessSettings() {
  const user = useAppSelector(selectUser)
  const { data: memory, isPending } = useMemory()
  const { remove, clear, clearHistory } = useMemoryMutations()
  const [deleteOpen, setDeleteOpen] = useState(false)
  const [typed, setTyped] = useState('')

  const exportData = async () => {
    const [items, conversations] = await Promise.allSettled([
      assistantApi.memory(),
      assistantApi.conversations(),
    ])
    const payload = {
      exported_at: new Date().toISOString(),
      user,
      memory: items.status === 'fulfilled' ? items.value.items : [],
      conversations: conversations.status === 'fulfilled' ? conversations.value.conversations : [],
    }
    saveBlob(new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' }), 'volta-my-data.json')
  }

  return (
    <div className="flex flex-col gap-[14px]">
      <div className="grid gap-[14px] xl:grid-cols-2">
        <Card title="People with access" action={<SampleBadge />}>
          <ul className="divide-y divide-line">
            {SAMPLE.members.map((member) => (
              <li key={member.name} className="flex items-center justify-between gap-3 py-3 text-[12px]">
                <div>
                  <p className="text-[13px] text-ink">{member.name}</p>
                  <p className="text-mute">{member.scope}</p>
                </div>
                <Badge tone={member.role === 'Owner' ? 'orange' : 'neutral'}>{member.role}</Badge>
              </li>
            ))}
          </ul>
          <Button size="xs" variant="subtle" className="mt-3" disabled>
            Invite member · soon
          </Button>
        </Card>
        <Card title="Installer access">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <p className="mb-2 text-[12px] font-semibold text-ink">Can see</p>
              <ul className="flex flex-col gap-2 text-[12px] text-ink-2">
                {CAN_SEE.map((item) => (
                  <li key={item} className="flex items-center gap-2">
                    <CheckIcon size={13} className="text-success" /> {item}
                  </li>
                ))}
              </ul>
            </div>
            <div>
              <p className="mb-2 text-[12px] font-semibold text-ink">Can’t see</p>
              <ul className="flex flex-col gap-2 text-[12px] text-ink-2">
                {CANNOT_SEE.map((item) => (
                  <li key={item} className="flex items-center gap-2">
                    <CloseIcon size={13} className="text-danger" /> {item}
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </Card>
      </div>
      <Card
        title="What Suryaa remembers"
        action={
          memory?.items.length ? (
            <Button size="xs" variant="ghost" onClick={() => clear.mutate()} disabled={clear.isPending}>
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
                  onClick={() => remove.mutate(item.id)}
                >
                  <TrashIcon size={14} />
                </Button>
              </li>
            ))}
          </ul>
        )}
      </Card>
      <Card title="Data controls">
        <div className="flex flex-col gap-4">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-[12px] text-ink-2">
              Download a copy of your profile, memory and conversations.
            </p>
            <Button
              size="xs"
              variant="subtle"
              icon={<DownloadIcon size={14} />}
              onClick={() => void exportData()}
            >
              Download my data
            </Button>
          </div>
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-[12px] text-ink-2">Delete all Suryaa conversations.</p>
            <Button
              size="xs"
              variant="subtle"
              onClick={() => clearHistory.mutate()}
              disabled={clearHistory.isPending}
            >
              Clear chat history
            </Button>
          </div>
          {clearHistory.isError && (
            <p className="text-[12px] text-danger">{errorMessage(clearHistory.error)}</p>
          )}
          <div className="rounded-[12px] border border-danger/40 p-4">
            <p className="text-[13px] font-semibold text-danger">Danger zone</p>
            <p className="mt-1 text-[12px] text-ink-2">
              Delete your account and every reading, document and conversation. This can’t be undone.
            </p>
            <Button size="xs" variant="danger" className="mt-3" onClick={() => setDeleteOpen(true)}>
              Delete account
            </Button>
          </div>
        </div>
      </Card>
      <Modal open={deleteOpen} onClose={() => setDeleteOpen(false)} title="Delete your account">
        <div className="flex flex-col gap-4 p-5">
          <p className="text-[13px] text-ink-2">
            Type <strong className="text-ink">DELETE</strong> to confirm. Account deletion is being finalised
            on our side, so this request is sent to support for now.
          </p>
          <Input
            aria-label="Type DELETE to confirm"
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
          />
          <Button variant="danger" disabled={typed !== 'DELETE'} onClick={() => setDeleteOpen(false)}>
            Request deletion
          </Button>
        </div>
      </Modal>
    </div>
  )
}
