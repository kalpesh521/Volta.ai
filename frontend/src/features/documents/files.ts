import type { DocType, KnowledgeDocument } from '@/api/endpoints/knowledge'

/** Photo types the server reads with OCR. HEIC is not among them: browsers outside Safari cannot decode it. */
export const IMAGE_EXTENSIONS = ['.jpg', '.jpeg', '.png', '.webp'] as const
const HEIC_EXTENSIONS = ['.heic', '.heif']

/** What the server accepts (backend/app/modules/knowledge/extraction/detect.py, detected by content; KNOWLEDGE_MAX_UPLOAD_BYTES). */
export const UPLOAD_EXTENSIONS = ['.pdf', '.txt', '.md', '.markdown', ...IMAGE_EXTENSIONS] as const
export const UPLOAD_ACCEPT = UPLOAD_EXTENSIONS.join(',')
export const MAX_UPLOAD_BYTES = 15 * 1024 * 1024

/** The picker hint wherever the accepted formats are described. */
export const UPLOAD_HINT = 'PDF, photo (JPG, PNG, WebP) or text, up to 15 MB'

/**
 * The types a homeowner may upload, in picker order: a bill first, since checking bills is the main task.
 * Manuals and tariffs are added by the Volta team.
 */
export const USER_DOC_TYPES: readonly { value: DocType; label: string }[] = [
  { value: 'electricity_bill', label: 'Electricity bill' },
  { value: 'installation_warranty', label: 'Warranty or installation report' },
]

/** The dropzone heading for each uploadable type. */
export const DROP_COPY: Record<DocType, string> = {
  electricity_bill: 'Drop an electricity bill',
  installation_warranty: 'Drop a warranty or installation report',
}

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
  const ext = extensionOf(file.name)
  if (HEIC_EXTENSIONS.includes(ext))
    return 'HEIC photos aren’t supported yet. Export the photo as JPG or PNG and try again.'
  if (!(UPLOAD_EXTENSIONS as readonly string[]).includes(ext))
    return 'Upload a PDF, a photo (JPG, PNG or WebP) or a text file.'
  if (file.size === 0) return 'That file is empty.'
  if (file.size > MAX_UPLOAD_BYTES) return 'That file is larger than 15 MB.'
  return null
}

/** True for a photo the server will read with OCR (it takes longer than a text PDF). */
export function isImageUpload(file: Pick<File, 'name'>) {
  return (IMAGE_EXTENSIONS as readonly string[]).includes(extensionOf(file.name))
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
  'image/jpeg': '.jpg',
  'image/png': '.png',
  'image/webp': '.webp',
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

type ExtractionFields = Partial<Pick<KnowledgeDocument, 'extraction_method' | 'extraction_quality' | 'filename'>>

/** A warning for a document whose text was read poorly, or null when the text is fine (or the server didn't say). */
export function extractionNotice(doc: ExtractionFields): string | null {
  return doc.extraction_quality === 'low'
    ? 'Some text may be missing. Check the details below, or upload a sharper photo.'
    : null
}

/**
 * A short label for how the text was obtained, or null for ordinary text files so only photos and scans are marked.
 * A poor read says so first, since that is what the homeowner needs to act on.
 */
export function extractionLabel(doc: ExtractionFields): string | null {
  if (doc.extraction_quality === 'low') return 'Some text may be missing'
  if (doc.extraction_method === 'ocr' && doc.filename && isImageUpload({ name: doc.filename })) return 'Read from photo'
  if (doc.extraction_method === 'ocr' || doc.extraction_method === 'mixed') return 'Scanned'
  return null
}
