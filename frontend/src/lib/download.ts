export function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

/** The parts of a browser window `openSandboxedHtml` uses (so it can be tested without a DOM). */
export type PopupWindow = Pick<Window, 'close'> & {
  opener: unknown
  document: Pick<Document, 'title' | 'createElement'> & { body: Pick<HTMLElement, 'replaceChildren' | 'style'> }
}

/**
 * Open an empty tab NOW, inside the click handler, so popup blockers allow it; fill it once the content arrives.
 * Returns null when the browser blocked it anyway.
 */
export function openPendingWindow(open: (url: string, target: string) => Window | null = window.open.bind(window)) {
  const win = open('', '_blank') as PopupWindow | null
  if (!win) return null
  win.opener = null // the new tab cannot reach back into the app
  win.document.title = 'Opening…'
  return win
}

/**
 * Show untrusted HTML in `win` inside a fully sandboxed frame: no scripts, no same-origin access, no forms, no
 * top navigation. Safer than a blob URL, which would run with the app's own origin.
 */
export function openSandboxedHtml(win: PopupWindow, html: string, title: string) {
  const frame = win.document.createElement('iframe')
  frame.setAttribute('sandbox', '')
  frame.setAttribute('referrerpolicy', 'no-referrer')
  frame.setAttribute('title', title)
  frame.srcdoc = html
  frame.style.cssText = 'border:0;width:100%;height:100vh;display:block'
  win.document.title = title
  win.document.body.style.margin = '0'
  win.document.body.replaceChildren(frame)
}
