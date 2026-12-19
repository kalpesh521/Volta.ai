/**
 * A scriptable stand-in for XMLHttpRequest in node tests: records what was sent and lets the test drive upload
 * progress, the response, a network failure or an abort. Install with `vi.stubGlobal('XMLHttpRequest', FakeXhr)`.
 */
type Handler = ((event: { loaded: number; total: number; lengthComputable: boolean }) => void) | null

export class FakeXhr {
  static instances: FakeXhr[] = []
  /** When set, every new request answers at once with this. */
  static autoRespond: { status: number; body: string; contentType?: string } | null = null

  method = ''
  url = ''
  withCredentials = false
  headers: Record<string, string> = {}
  body: unknown = null
  status = 0
  responseText = ''
  aborted = false
  private contentType = ''

  upload: { onprogress: Handler; onload: (() => void) | null } = { onprogress: null, onload: null }
  onload: (() => void) | null = null
  onerror: (() => void) | null = null
  ontimeout: (() => void) | null = null
  onabort: (() => void) | null = null
  onloadend: (() => void) | null = null

  constructor() {
    FakeXhr.instances.push(this)
  }

  static reset() {
    FakeXhr.instances = []
    FakeXhr.autoRespond = null
  }

  static last() {
    return FakeXhr.instances[FakeXhr.instances.length - 1]!
  }

  open(method: string, url: string) {
    this.method = method
    this.url = url
  }
  setRequestHeader(name: string, value: string) {
    this.headers[name] = value
  }
  getResponseHeader(name: string) {
    return name.toLowerCase() === 'content-type' ? this.contentType : null
  }
  send(body: unknown) {
    this.body = body
    const auto = FakeXhr.autoRespond
    if (auto) queueMicrotask(() => this.respond(auto.status, auto.body, auto.contentType))
  }
  abort() {
    this.aborted = true
    this.onabort?.()
    this.onloadend?.()
  }

  progress(loaded: number, total: number, lengthComputable = true) {
    this.upload.onprogress?.({ loaded, total, lengthComputable })
  }
  respond(status: number, body: string, contentType = 'application/json') {
    this.upload.onload?.()
    this.status = status
    this.responseText = body
    this.contentType = contentType
    this.onload?.()
    this.onloadend?.()
  }
  fail() {
    this.onerror?.()
    this.onloadend?.()
  }
}
