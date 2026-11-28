import { ButtonLink } from '@/components/ui/Button'
import { ArrowRightIcon } from '@/components/ui/icons'

export function FinalCta() {
  return (
    <section id="get-started" className="px-4 py-20 sm:px-8 lg:px-12">
      <div className="relative mx-auto max-w-[1344px] overflow-hidden rounded-[28px] bg-obsidian px-6 py-20 text-center lg:py-28">
        <div
          aria-hidden
          className="absolute inset-x-0 -bottom-1/2 mx-auto aspect-square w-[min(900px,140%)] rounded-full bg-sunrise opacity-40 blur-[120px]"
        />
        <div className="relative">
          <h2 className="font-display text-[40px] leading-[1.02] font-semibold tracking-[-0.03em] text-white lg:text-[72px]">
            Let your sun think for you.
          </h2>
          <p className="mx-auto mt-5 max-w-[480px] text-[16px] text-silver">
            Set up in about three minutes. Nothing runs without your say-so.
          </p>
          <div className="mt-10 flex flex-wrap justify-center gap-3">
            <ButtonLink href="/register" size="lg" icon={<ArrowRightIcon size={16} />}>
              Create free account
            </ButtonLink>
            <ButtonLink
              href="#contact"
              size="lg"
              variant="secondary"
              className="border-white/25 bg-white/5 text-white hover:bg-white/10"
            >
              Talk to us
            </ButtonLink>
          </div>
        </div>
      </div>
    </section>
  )
}
