import { numbersContent } from '@/content/landing'

export function NumbersBand() {
  const t = numbersContent
  return (
    <section aria-label={t.label} className="border-y border-line">
      <div className="mx-auto grid max-w-[1440px] grid-cols-2 gap-y-10 px-4 py-14 sm:px-8 lg:grid-cols-4 lg:px-12">
        {t.items.map((item, i) => (
          <div key={i} className="text-center">
            <p className="font-display text-[36px] font-semibold tracking-[-0.03em] text-sunrise lg:text-[52px]">
              {item.figure}
            </p>
            <p className="mt-1 text-[13px] text-ink-2">{item.label}</p>
          </div>
        ))}
        <p className="col-span-full text-center text-[11px] text-mute">{t.note}</p>
      </div>
    </section>
  )
}
