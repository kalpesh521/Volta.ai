import type { KnowledgeDocument } from '@/api/endpoints/knowledge'
import { Badge } from '@/components/app/Badge'
import { extractionLabel } from './files'

/** Marks a document read from a photo or scan, warning when some of its text may be missing; nothing otherwise. */
export function ExtractionBadge({
  doc,
  className,
}: {
  doc: Pick<KnowledgeDocument, 'extraction_method' | 'extraction_quality' | 'filename'>
  className?: string
}) {
  const label = extractionLabel(doc)
  if (!label) return null
  return (
    <Badge tone={doc.extraction_quality === 'low' ? 'yellow' : 'neutral'} className={className}>
      {label}
    </Badge>
  )
}
