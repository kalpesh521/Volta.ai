import { request, requestBlob, uploadWithProgress } from '../http'
import type { UploadCallbacks } from '../uploadProgress'

/** The document types a homeowner may upload (manuals, tariffs and policies are added by the Volta team). */
export type DocType = 'electricity_bill' | 'installation_warranty'

export type KnowledgeDocument = {
  id: string
  scope: string
  doc_type: string
  status: 'pending_review' | 'published' | 'rejected' | 'superseded'
  title: string
  /** The uploaded file's name, extension included; use it when saving a download. */
  filename: string | null
  household_id: string | null
  brand: string | null
  page_count: number | null
  chunk_count: number | null
  byte_size: number | null
  created_at: string
  /** How the text was obtained: `mixed` is a scanned PDF where some pages were read with OCR. */
  extraction_method?: 'text' | 'ocr' | 'mixed'
  /** `low` when OCR was unsure or found little text; the homeowner should check it or upload a sharper photo. */
  extraction_quality?: 'good' | 'low'
  /** Mean OCR word confidence, 0-100; null when no page was read with OCR. */
  ocr_confidence?: number | null
  ocr_page_count?: number
  bill: {
    units_kwh: number | null
    tariff_category: string | null
    sanctioned_load_kw: number | null
    amount_inr: number | null
  } | null
}

export const knowledgeApi = {
  /** `householdId` lists that home's files plus the ones not tied to any home; omitted = all of the caller's. */
  list: (householdId?: string | null) =>
    request<KnowledgeDocument[]>('/knowledge/documents', { query: { household_id: householdId } }),
  /**
   * Upload one file. The server reads it (OCR for photos and scans), masks personal details, scans it for unsafe
   * instructions and indexes it inside this one request, so `onUploaded` marks the start of that wait.
   */
  upload: (
    file: File,
    docType: DocType,
    title: string,
    householdId?: string | null,
    options: UploadCallbacks & { signal?: AbortSignal } = {},
  ) => {
    const form = new FormData()
    form.set('file', file)
    form.set('doc_type', docType)
    form.set('title', title)
    if (householdId) form.set('household_id', householdId)
    return uploadWithProgress<KnowledgeDocument>('/knowledge/documents', form, options)
  },
  remove: (id: string) => request<void>(`/knowledge/documents/${id}`, { method: 'DELETE' }),
  download: (id: string) => requestBlob(`/knowledge/documents/${id}/file`),
}
