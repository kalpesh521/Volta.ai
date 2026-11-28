import { describe, expect, it } from 'vitest'
import { createSseParser } from './sse'

describe('createSseParser', () => {
  it('parses frames split across chunks', () => {
    const parse = createSseParser()
    expect(parse('event: status\ndata: {"stage":"underst')).toEqual([])
    expect(parse('anding"}\n\nevent: final\ndata: {"ok":true}\n\n')).toEqual([
      { event: 'status', data: '{"stage":"understanding"}' },
      { event: 'final', data: '{"ok":true}' },
    ])
  })

  it('joins multi-line data, ignores comments and handles CRLF', () => {
    const parse = createSseParser()
    expect(parse(': keep-alive\r\n\r\ndata: a\r\ndata: b\r\n\r\n')).toEqual([
      { event: 'message', data: 'a\nb' },
    ])
  })
})
