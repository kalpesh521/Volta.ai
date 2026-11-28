import { Logo } from '@/components/ui/Logo'
import { FOOTER_COLUMNS } from '@/content/landing'

export function Footer() {
  return (
    <footer id="contact" className="border-t border-line bg-page">
      <div className="mx-auto grid max-w-[1440px] gap-12 px-4 py-16 sm:px-8 lg:grid-cols-[1.4fr_repeat(4,1fr)] lg:px-12">
        <div>
          <Logo />
          <p className="mt-4 max-w-[280px] text-[14px] text-mute">
            AI energy co-pilot for solar homes. Your sun, fully understood.
          </p>
        </div>
        {FOOTER_COLUMNS.map((column) => (
          <nav key={column.title} aria-label={column.title}>
            <p className="text-[13px] font-medium text-ink">{column.title}</p>
            <ul className="mt-4 space-y-2.5">
              {column.links.map((link) => (
                <li key={link}>
                  <a href="#top" className="text-[14px] text-mute transition-colors hover:text-ink">
                    {link}
                  </a>
                </li>
              ))}
            </ul>
          </nav>
        ))}
      </div>
      <div className="mx-auto flex max-w-[1440px] flex-col gap-2 border-t border-line px-4 py-6 text-[12px] text-mute sm:flex-row sm:justify-between sm:px-8 lg:px-12">
        <p>© {new Date().getFullYear()} Volta.ai</p>
        <p>Made for sunny rooftops in India.</p>
      </div>
    </footer>
  )
}
