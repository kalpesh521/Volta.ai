import { useCallback, useEffect, useRef, useState, type Ref } from 'react'
import { useAppDispatch, useAppSelector } from '@/app/hooks'
import { SendIcon } from '@/components/ui/icons'
import { cn } from '@/lib/cn'
import { useSuggestedPrompts } from '../hooks'
import { askSuryaa, selectSuryaaPending } from '../suryaaSlice'

const FADE = '28px'

/**
 * Suggestion chips. From `sm` up they wrap (at most four, so two lines at most). On a phone they scroll sideways with
 * snap points and a fade on whichever edge still has chips behind it; a chip is never cut or truncated.
 */
function Suggestions({ disabled, onAsk }: { disabled: boolean; onAsk: (prompt: string) => void }) {
  const prompts = useSuggestedPrompts(4)
  const list = useRef<HTMLUListElement>(null)
  const [edges, setEdges] = useState({ start: false, end: false })

  const measure = useCallback(() => {
    const node = list.current
    if (!node) return
    const scrollable = node.scrollWidth - node.clientWidth > 1
    setEdges({
      start: scrollable && node.scrollLeft > 1,
      end: scrollable && node.scrollLeft < node.scrollWidth - node.clientWidth - 1,
    })
  }, [])

  useEffect(() => {
    measure()
    const node = list.current
    if (!node || typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(measure)
    observer.observe(node)
    return () => observer.disconnect()
  }, [measure, prompts.length])

  const mask =
    edges.start || edges.end
      ? `linear-gradient(to right, ${edges.start ? 'transparent' : '#000'} 0, #000 ${edges.start ? FADE : '0px'}, #000 calc(100% - ${edges.end ? FADE : '0px'}), ${edges.end ? 'transparent' : '#000'} 100%)`
      : undefined

  return (
    <ul
      ref={list}
      onScroll={measure}
      aria-label="Try asking"
      style={mask ? { maskImage: mask, WebkitMaskImage: mask } : undefined}
      className="-mx-1 flex snap-x snap-mandatory scroll-px-1 gap-2 overflow-x-auto px-1 py-0.5 scrollbar-none sm:mx-0 sm:snap-none sm:flex-wrap sm:overflow-visible sm:px-0"
    >
      {prompts.map((prompt) => (
        <li key={prompt} className="shrink-0 snap-start">
          <button
            type="button"
            disabled={disabled}
            onClick={() => onAsk(prompt)}
            onFocus={(event) => {
              event.currentTarget.scrollIntoView({ block: 'nearest', inline: 'nearest' })
            }}
            className="min-h-9 rounded-full border border-line px-3 text-[12px] whitespace-nowrap text-ink-2 hover:border-volta/40 hover:text-ink disabled:opacity-50"
          >
            {prompt}
          </button>
        </li>
      ))}
      {/* Room after the last chip so it can scroll fully clear of the fade. */}
      <li aria-hidden className={cn('w-4 shrink-0 sm:hidden', !prompts.length && 'hidden')} />
    </ul>
  )
}

export function Composer({
  showSuggestions = true,
  autoFocus = false,
  inputRef,
}: {
  showSuggestions?: boolean
  autoFocus?: boolean
  inputRef?: Ref<HTMLInputElement>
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
      {showSuggestions && <Suggestions disabled={pending} onAsk={ask} />}
      <form
        onSubmit={(event) => {
          event.preventDefault()
          ask(text)
        }}
        className="flex items-center gap-2 rounded-[14px] border border-line bg-field p-1.5 pl-4 focus-within:border-volta/50"
      >
        <input
          ref={inputRef}
          value={text}
          maxLength={500}
          autoFocus={autoFocus}
          onChange={(event) => setText(event.target.value)}
          aria-label="Ask Suryaa a question"
          placeholder="Ask about your energy…"
          className="h-10 min-w-0 flex-1 bg-transparent text-[13px] text-ink placeholder:text-mute focus:outline-none"
        />
        <button
          type="submit"
          disabled={pending || text.trim().length < 2}
          aria-label="Send"
          className="grid size-10 shrink-0 place-items-center rounded-[10px] bg-sunrise text-obsidian disabled:opacity-40"
        >
          <SendIcon size={16} />
        </button>
      </form>
      <p className="text-center text-[10px] text-pretty text-mute">
        Numbers come from your system. Suryaa never switches anything without your confirmation.
      </p>
    </div>
  )
}
