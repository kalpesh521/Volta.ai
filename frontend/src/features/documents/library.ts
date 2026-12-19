import type { DocType, KnowledgeDocument } from '@/api/endpoints/knowledge'
import { USER_DOC_TYPES } from './files'

/**
 * Pure rules for the "Bills & documents" page: which files a filter shows, how the filter and the checked bill
 * live in the URL, and which bill the Bill check card shows. Kept free of React so every rule is unit tested.
 */

/** The canonical route of the page; `/app/bills` redirects here. */
export const LIBRARY_PATH = '/app/documents'

export type FileFilter = 'all' | 'bill' | 'warranty' | 'manual'
type FileCategory = Exclude<FileFilter, 'all'>

/** The filter chips, in display order. */
export const FILE_FILTERS: readonly { value: FileFilter; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'bill', label: 'Bills' },
  { value: 'warranty', label: 'Warranties' },
  { value: 'manual', label: 'Manuals' },
]

/** URL search parameters the page owns. */
export const LIBRARY_PARAMS = { filter: 'type', bill: 'bill' } as const

/** What the file list says when a filter has nothing to show. */
export const EMPTY_FILES_COPY: Record<FileFilter, { title: string; body: string }> = {
  all: { title: 'No files yet', body: 'Upload a bill, a warranty or an installation report.' },
  bill: {
    title: 'No bills yet',
    body: 'Upload your latest electricity bill and Volta will check it against your meter.',
  },
  warranty: {
    title: 'No warranties yet',
    body: 'Add your warranty or installation report so Suryaa can answer from it.',
  },
  manual: {
    title: 'No manuals yet',
    body: 'Inverter and battery manuals are added by the Volta team for your equipment.',
  },
}

/** The filter a document type belongs to, or null for types that show only under "All" (tariffs, policies). */
export function fileCategory(docType: string): FileCategory | null {
  if (docType === 'electricity_bill') return 'bill'
  if (docType === 'installation_warranty') return 'warranty'
  if (docType.endsWith('_manual')) return 'manual'
  return null
}

export function isBill(doc: Pick<KnowledgeDocument, 'doc_type'>) {
  return fileCategory(doc.doc_type) === 'bill'
}

export function filterFiles<T extends Pick<KnowledgeDocument, 'doc_type'>>(
  docs: readonly T[],
  filter: FileFilter,
) {
  return filter === 'all' ? [...docs] : docs.filter((doc) => fileCategory(doc.doc_type) === filter)
}

/** How many files each filter chip would show. */
export function countFiles(docs: readonly Pick<KnowledgeDocument, 'doc_type'>[]): Record<FileFilter, number> {
  const counts: Record<FileFilter, number> = { all: docs.length, bill: 0, warranty: 0, manual: 0 }
  for (const doc of docs) {
    const category = fileCategory(doc.doc_type)
    if (category) counts[category] += 1
  }
  return counts
}

/** The bills among the documents, newest upload first (the server's order is not relied on). */
export function billsOf<T extends Pick<KnowledgeDocument, 'doc_type' | 'created_at'>>(
  docs: readonly T[],
): T[] {
  return docs.filter(isBill).sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at))
}

/** The newest bill Volta could read an amount from: the one the headline tiles describe. */
export function latestReadBill<T extends { bill: { amount_inr: number | null } | null }>(
  bills: readonly T[],
): T | undefined {
  return bills.find((bill) => bill.bill?.amount_inr != null)
}

/**
 * The bill the Bill check card shows: the one picked in the URL when it is still on file, else the newest.
 * A link to a deleted (or another home's) bill quietly falls back to the newest instead of an error.
 */
export function checkedBill<T extends Pick<KnowledgeDocument, 'id'>>(
  bills: readonly T[],
  selectedId: string | null,
): { bill: T; isLatest: boolean } | null {
  const newest = bills[0]
  if (!newest) return null
  const picked = selectedId ? bills.find((bill) => bill.id === selectedId) : undefined
  return picked && picked !== newest ? { bill: picked, isLatest: false } : { bill: newest, isLatest: true }
}

export function parseFileFilter(raw: string | null): FileFilter {
  return FILE_FILTERS.some((option) => option.value === raw) ? (raw as FileFilter) : 'all'
}

export function parseLibraryParams(params: URLSearchParams): { filter: FileFilter; billId: string | null } {
  return {
    filter: parseFileFilter(params.get(LIBRARY_PARAMS.filter)),
    billId: params.get(LIBRARY_PARAMS.bill) || null,
  }
}

/**
 * A copy of `params` with `key` set, or removed when `value` is null. "All" is the default filter, so it is
 * removed rather than written, keeping the plain URL canonical.
 */
export function withParam(params: URLSearchParams, key: string, value: string | null): URLSearchParams {
  const next = new URLSearchParams(params)
  const isDefault = key === LIBRARY_PARAMS.filter && value === 'all'
  if (value === null || value === '' || isDefault) next.delete(key)
  else next.set(key, value)
  return next
}

/** A link to the page, optionally filtered and with a bill picked for the Bill check. */
export function libraryHref({ filter, billId }: { filter?: FileFilter; billId?: string } = {}) {
  let params = new URLSearchParams()
  if (filter) params = withParam(params, LIBRARY_PARAMS.filter, filter)
  if (billId) params = withParam(params, LIBRARY_PARAMS.bill, billId)
  const query = params.toString()
  return query ? `${LIBRARY_PATH}?${query}` : LIBRARY_PATH
}

/** Where the old Bills page (`/app/bills`) sends bookmarks and old links. */
export const LEGACY_BILLS_REDIRECT = libraryHref({ filter: 'bill' })

/**
 * The types the "Add a file" card offers. Until a bill is on file the "No bills yet" card is the one place to
 * upload a bill, so this card offers only the other types and the page never shows two bill dropzones.
 */
export function addFileTypes(hasBills: boolean): readonly { value: DocType; label: string }[] {
  return hasBills ? USER_DOC_TYPES : USER_DOC_TYPES.filter((option) => option.value !== 'electricity_bill')
}

/** A link that opens Ask Suryaa with `question` already asked. */
export function askSuryaaHref(question: string) {
  return `/app/suryaa?q=${encodeURIComponent(question)}`
}

/** Ask Suryaa about one file by its title. */
export function askAboutFileHref(title: string) {
  return askSuryaaHref(`What does “${title}” say?`)
}

/** The starter questions on the "Ask about your documents" card. */
export const SUGGESTED_QUESTIONS = [
  'How many units were on my last bill?',
  'What does my battery warranty cover?',
  'When was my system installed?',
] as const
