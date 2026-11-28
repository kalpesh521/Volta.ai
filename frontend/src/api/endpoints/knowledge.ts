import { request, requestBlob } from '../http'

export type DocType = 'electricity_bill' | 'installation_warranty'

export type KnowledgeDocument = {
  id: string
  scope: string
  doc_type: string
  status: 'pending_review' | 'published' | 'rejected' | 'superseded'
  title: string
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
  list: () => request<KnowledgeDocument[]>('/knowledge/documents'),
  upload: (file: File, docType: DocType, title: string) => {
    const form = new FormData()
    form.set('file', file)
    form.set('doc_type', docType)
    form.set('title', title)
    return request<KnowledgeDocument>('/knowledge/documents', { method: 'POST', body: form })
  },
  remove: (id: string) => request<void>(`/knowledge/documents/${id}`, { method: 'DELETE' }),
  download: (id: string) => requestBlob(`/knowledge/documents/${id}/file`),
}
