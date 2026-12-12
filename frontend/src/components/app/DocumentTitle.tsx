const BRAND = 'Volta.ai'

/** The tab title for a page, e.g. "Pricing · Volta.ai". */
const documentTitle = (page?: string) => (page ? `${page} · ${BRAND}` : `${BRAND} · Your sun, fully understood`)

/**
 * Sets the browser tab title while the page is mounted. React 19 hoists `<title>` into `<head>`,
 * so screen-reader users and people with many tabs open can tell pages apart.
 */
export function DocumentTitle({ page }: { page?: string }) {
  return <title>{documentTitle(page)}</title>
}
