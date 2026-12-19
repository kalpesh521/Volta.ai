import { useId } from 'react'
import type { ConsentScope } from '@/api/endpoints/mcp'
import { AlertIcon } from '@/components/ui/icons'
import { cn } from '@/lib/cn'
import { AI_APPS_COPY } from '../../copy'

const t = AI_APPS_COPY.consent

/** One checkbox per requested permission; device-related ones are styled as a warning. */
export function ScopeList({
  scopes,
  selected,
  onToggle,
  disabled,
}: {
  scopes: readonly ConsentScope[]
  selected: readonly string[]
  onToggle: (scope: string, on: boolean) => void
  disabled?: boolean
}) {
  const id = useId()
  const emptyId = `${id}-empty`
  const none = selected.length === 0
  return (
    <fieldset
      disabled={disabled}
      className="flex min-w-0 flex-col gap-2.5"
      aria-describedby={none ? emptyId : undefined}
    >
      <legend className="mb-1 text-[13px] font-semibold text-ink">{t.scopesLegend}</legend>
      <ul className="flex flex-col gap-2">
        {scopes.map((scope) => {
          const inputId = `${id}-${scope.scope}`
          const descriptionId = `${inputId}-desc`
          return (
            <li key={scope.scope}>
              <label
                htmlFor={inputId}
                className={cn(
                  'flex cursor-pointer items-start gap-3 rounded-[12px] border px-4 py-3 transition-colors has-focus-visible:ring-2 has-focus-visible:ring-volta/50 has-disabled:cursor-not-allowed',
                  scope.sensitive
                    ? 'border-solar/55 bg-solar/10'
                    : 'border-line bg-field/40 hover:border-line-strong',
                )}
              >
                <input
                  id={inputId}
                  type="checkbox"
                  checked={selected.includes(scope.scope)}
                  onChange={(event) => onToggle(scope.scope, event.target.checked)}
                  aria-describedby={descriptionId}
                  className="mt-0.5 size-4 shrink-0 accent-volta focus:outline-none"
                />
                <span className="flex min-w-0 flex-col gap-1">
                  <span className="text-[13px] font-semibold text-ink">{scope.label}</span>
                  <span id={descriptionId} className="flex flex-col gap-1.5 text-[12px] text-ink-2">
                    {scope.description}
                    {scope.sensitive && (
                      <span className="flex items-start gap-1.5 font-medium text-accent-ink">
                        <AlertIcon size={13} className="mt-px shrink-0" aria-hidden />
                        {t.sensitiveNote}
                      </span>
                    )}
                  </span>
                </span>
              </label>
            </li>
          )
        })}
      </ul>
      {none && (
        <p id={emptyId} className="text-[12px] text-mute">
          {t.noScopes}
        </p>
      )}
    </fieldset>
  )
}
