import { request, requestBlob } from '../http'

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
  upload: (file: File, docType: DocType, title: string, householdId?: string | null) => {
    const form = new FormData()
    form.set('file', file)
    form.set('doc_type', docType)
    form.set('title', title)
    if (householdId) form.set('household_id', householdId)
    return request<KnowledgeDocument>('/knowledge/documents', { method: 'POST', body: form })
  },
  remove: (id: string) => request<void>(`/knowledge/documents/${id}`, { method: 'DELETE' }),
  download: (id: string) => requestBlob(`/knowledge/documents/${id}/file`),
}
