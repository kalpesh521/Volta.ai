import { Link } from 'react-router'
import { Logo } from '@/components/ui/Logo'
import { footerContent } from '@/content/landing'

const linkClass = 'text-[14px] text-mute transition-colors hover:text-ink'

export function Footer() {
  const t = footerContent

  return (
    <footer className="border-t border-line bg-page">
      <div className="mx-auto grid max-w-[1440px] gap-12 px-4 py-16 sm:px-8 lg:grid-cols-[1.4fr_repeat(3,1fr)] lg:px-12">
        <div>
          <Logo />
          <p className="mt-4 max-w-[280px] text-[14px] text-mute">{t.tagline}</p>
        </div>
        {t.columns.map((column) => (
          <nav key={column.title} aria-label={column.title} className="min-w-0">
            <p className="text-[13px] font-medium text-ink">{column.title}</p>
            <ul className="mt-4 space-y-2.5">
              {column.links.map((link) => (
                <li key={link.label}>
                  {/* Entries without a page yet stay as placeholders pointing back to the top of the landing page. */}
                  {link.href ? (
                    <Link to={link.href} className={linkClass}>
                      {link.label}
                    </Link>
                  ) : (
                    <a href="/#top" className={linkClass}>
                      {link.label}
                    </a>
                  )}
                </li>
              ))}
            </ul>
          </nav>
        ))}
      </div>
      <div className="mx-auto flex max-w-[1440px] flex-col gap-2 border-t border-line px-4 py-6 text-[12px] text-mute sm:flex-row sm:justify-between sm:px-8 lg:px-12">
        <p>© {new Date().getFullYear()} Volta.ai</p>
        <p>{t.madeIn}</p>
      </div>
    </footer>
  )
}
