import { useState } from 'react'
import { useAppDispatch, useAppSelector } from '@/app/hooks'
import { SendIcon } from '@/components/ui/icons'
import { SUGGESTED_PROMPTS } from '../prompts'
import { askSuryaa, selectSuryaaPending } from '../suryaaSlice'

export function Composer({
  showSuggestions = true,
  autoFocus = false,
}: {
  showSuggestions?: boolean
  autoFocus?: boolean
}) {
  const dispatch = useAppDispatch()
  const pending = useAppSelector(selectSuryaaPending)
  const [text, setText] = useState('')

  const ask = (question: string) => {
    const trimmed = question.trim()
    if (trimmed.length < 2 || pending) return
    setText('')
    void dispatch(askSuryaa(trimmed))
  }

  return (
    <div className="flex flex-col gap-3">
      {showSuggestions && (
        <ul className="flex gap-2 overflow-x-auto pb-1 scrollbar-none" aria-label="Try asking">
          {SUGGESTED_PROMPTS.map((prompt) => (
            <li key={prompt} className="shrink-0">
              <button
                type="button"
                disabled={pending}
                onClick={() => ask(prompt)}
                className="min-h-9 rounded-full border border-line px-3 text-[12px] text-ink-2 hover:border-volta/40 hover:text-ink disabled:opacity-50"
              >
                {prompt}
              </button>
            </li>
          ))}
        </ul>
      )}
      <form
        onSubmit={(event) => {
          event.preventDefault()
          ask(text)
        }}
        className="flex items-center gap-2 rounded-[14px] border border-line bg-field p-1.5 pl-4 focus-within:border-volta/50"
      >
        <input
          value={text}
          maxLength={500}
          autoFocus={autoFocus}
          onChange={(event) => setText(event.target.value)}
          aria-label="Ask Suryaa a question"
          placeholder="Ask about your energy, bills or appliances…"
          className="h-10 min-w-0 flex-1 bg-transparent text-[13px] text-ink placeholder:text-mute focus:outline-none"
        />
        <button
          type="submit"
          disabled={pending || text.trim().length < 2}
          aria-label="Send"
          className="grid size-10 place-items-center rounded-[10px] bg-sunrise text-obsidian disabled:opacity-40"
        >
          <SendIcon size={16} />
        </button>
      </form>
      <p className="text-center text-[10px] text-mute">
        Numbers come from your system. Suryaa never switches anything without your confirmation.
      </p>
    </div>
  )
}
