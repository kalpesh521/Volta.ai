import type { DocType, KnowledgeDocument } from '@/api/endpoints/knowledge'

/** What the server accepts (backend/app/modules/knowledge/extract.py ALLOWED_SUFFIXES and KNOWLEDGE_MAX_UPLOAD_BYTES). */
export const UPLOAD_EXTENSIONS = ['.pdf', '.txt', '.md', '.markdown'] as const
export const UPLOAD_ACCEPT = UPLOAD_EXTENSIONS.join(',')
export const MAX_UPLOAD_BYTES = 15 * 1024 * 1024

/** The types a homeowner may upload, in picker order. Manuals and tariffs are added by the Volta team. */
export const USER_DOC_TYPES: readonly { value: DocType; label: string }[] = [
  { value: 'installation_warranty', label: 'Warranty or installation report' },
  { value: 'electricity_bill', label: 'Electricity bill' },
]

export const DOC_TYPE_LABEL: Record<string, string> = {
  electricity_bill: 'Bill',
  installation_warranty: 'Warranty',
  inverter_manual: 'Inverter manual',
  battery_manual: 'Battery manual',
}

export function extensionOf(name: string) {
  const dot = name.lastIndexOf('.')
  return dot > 0 ? name.slice(dot).toLowerCase() : ''
}

/**
 * Why this file cannot be uploaded, or null when it can. The file picker's `accept` is only a hint and a
 * drag-and-drop ignores it, so every path checks here before sending anything.
 */
export function uploadProblem(file: Pick<File, 'name' | 'size'>): string | null {
  if (!(UPLOAD_EXTENSIONS as readonly string[]).includes(extensionOf(file.name)))
    return 'Upload a PDF, TXT or Markdown file.'
  if (file.size === 0) return 'That file is empty.'
  if (file.size > MAX_UPLOAD_BYTES) return 'That file is larger than 15 MB.'
  return null
}

/** The document title proposed for an upload: the file name without its extension. */
export function titleFromFile(name: string) {
  const ext = extensionOf(name)
  const base = ext ? name.slice(0, -ext.length) : name
  return base.trim() || name
}

const EXTENSION_FOR_TYPE: Record<string, string> = {
  'application/pdf': '.pdf',
  'text/plain': '.txt',
  'text/markdown': '.md',
}

/**
 * The name to save a download under: the uploaded file name (it keeps its extension), else the title plus the
 * extension of the downloaded type, so the saved file always opens in the right app.
 */
export function downloadName(doc: Pick<KnowledgeDocument, 'title' | 'filename'>, mediaType: string) {
  if (doc.filename && extensionOf(doc.filename)) return doc.filename
  const ext = EXTENSION_FOR_TYPE[mediaType.split(';')[0]!.trim().toLowerCase()] ?? ''
  return extensionOf(doc.title) === ext ? doc.title : `${doc.title}${ext}`
}
