import { useId } from 'react'
import type { ConsentHome } from '@/api/endpoints/mcp'
import { Badge } from '@/components/app/Badge'
import { AI_APPS_COPY } from '../../copy'
import { homeDetail } from '../../view'

const t = AI_APPS_COPY.consent

/** Native radio cards (arrow keys move the choice); the app is limited to the one home picked here. */
export function HomePicker({
  homes,
  value,
  onChange,
  disabled,
}: {
  homes: readonly ConsentHome[]
  value: string | null
  onChange: (householdId: string) => void
  disabled?: boolean
}) {
  const name = useId()
  const hintId = `${name}-hint`
  return (
    <fieldset disabled={disabled} className="flex min-w-0 flex-col gap-2.5">
      <legend className="mb-1 text-[13px] font-semibold text-ink">{t.homeLegend}</legend>
      <p id={hintId} className="-mt-1 text-[12px] text-ink-2">
        {t.homeHint}
      </p>
      <div className="grid gap-2 sm:grid-cols-2">
        {homes.map((home) => {
          const detail = homeDetail(home)
          return (
            <label
              key={home.household_id}
              className="flex min-h-[64px] cursor-pointer items-start gap-3 rounded-[12px] border border-line bg-field/40 px-4 py-3 transition-colors hover:border-line-strong has-checked:border-volta/70 has-checked:bg-volta/[0.07] has-focus-visible:ring-2 has-focus-visible:ring-volta/50 has-disabled:cursor-not-allowed"
            >
              <input
                type="radio"
                name={name}
                value={home.household_id}
                checked={value === home.household_id}
                onChange={() => onChange(home.household_id)}
                aria-describedby={hintId}
                className="mt-0.5 size-4 shrink-0 accent-volta focus:outline-none"
              />
              <span className="flex min-w-0 flex-col gap-1">
                <span className="flex flex-wrap items-center gap-2">
                  <span className="text-[13px] font-semibold break-words text-ink">{home.label}</span>
                  {home.is_primary && <Badge>Primary</Badge>}
                </span>
                {detail && <span className="text-[12px] text-mute">{detail}</span>}
              </span>
            </label>
          )
        })}
      </div>
    </fieldset>
  )
}
