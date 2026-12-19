import { useState } from 'react'
import { knowledgeApi, type KnowledgeDocument } from '@/api/endpoints/knowledge'
import { errorMessage } from '@/api/errors'
import { saveBlob } from '@/lib/download'
import { downloadName } from './files'

/** Downloads one file at a time under its original name, keeping the last failure to show. */
export function useFileDownload() {
  const [downloadingId, setDownloadingId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const download = async (doc: KnowledgeDocument) => {
    setDownloadingId(doc.id)
    setError(null)
    try {
      const blob = await knowledgeApi.download(doc.id)
      saveBlob(blob, downloadName(doc, blob.type))
    } catch (failure) {
      setError(`Couldn’t download “${doc.title}”. ${errorMessage(failure)}`)
    } finally {
      setDownloadingId(null)
    }
  }

  return { download, downloadingId, error }
}
