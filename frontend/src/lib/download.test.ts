import { describe, expect, it, vi } from 'vitest'
import { openPendingWindow, openSandboxedHtml, type PopupWindow } from './download'

function fakeWindow() {
  const frame = { attrs: {} as Record<string, string>, srcdoc: '', style: { cssText: '' }, setAttribute(k: string, v: string) { this.attrs[k] = v } }
  const children: unknown[] = []
  const win = {
    opener: {} as unknown,
    close: vi.fn(),
    document: {
      title: '',
      createElement: vi.fn(() => frame),
      body: { style: { margin: '' }, replaceChildren: (...c: unknown[]) => children.splice(0, children.length, ...c) },
    },
  }
  return { win: win as unknown as PopupWindow, frame, children }
}

describe('openPendingWindow', () => {
  it('opens a blank tab synchronously and cuts its link back to the app', () => {
    const { win } = fakeWindow()
    const open = vi.fn(() => win as unknown as Window)
    expect(openPendingWindow(open)).toBe(win)
    expect(open).toHaveBeenCalledWith('', '_blank')
    expect(win.opener).toBeNull()
  })

  it('returns null when the popup is blocked', () => {
    expect(openPendingWindow(() => null)).toBeNull()
  })
})

describe('openSandboxedHtml', () => {
  it('puts the HTML in a frame with an empty sandbox (no scripts, no same origin)', () => {
    const { win, frame, children } = fakeWindow()
    openSandboxedHtml(win, '<p>report</p>', 'October 2026 report')
    expect(frame.attrs.sandbox).toBe('')
    expect(frame.srcdoc).toBe('<p>report</p>')
    expect(children).toEqual([frame])
    expect(win.document.title).toBe('October 2026 report')
  })
})
