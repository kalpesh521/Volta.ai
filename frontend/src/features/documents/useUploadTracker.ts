import { useCallback, useEffect, useReducer, useRef, useState } from 'react'
import type { DocType, KnowledgeDocument } from '@/api/endpoints/knowledge'
import { isAbortError } from '@/api/uploadProgress'
import { isImageUpload, titleFromFile } from './files'
import { useDocumentMutations } from './queries'
import { IDLE, isBusy, toUploadFailure, uploadReducer } from './uploadTracker'

/**
 * Runs one upload at a time through the tracker's state machine: real byte progress while sending, then the
 * server's reading wait, then the result. Owns the AbortController (Cancel) and the photo preview's object URL,
 * which is revoked when replaced, reset or unmounted.
 */
export function useUploadTracker({
  docType,
  onUploaded,
}: {
  docType: DocType
  onUploaded?: (doc: KnowledgeDocument) => void
}) {
  const { upload } = useDocumentMutations()
  const [state, dispatch] = useReducer(uploadReducer, IDLE)
  const [previewUrl, setPreviewUrl] = useState<string | null>(null)
  const controller = useRef<AbortController | null>(null)
  const onUploadedRef = useRef(onUploaded)
  useEffect(() => {
    onUploadedRef.current = onUploaded
  }, [onUploaded])

  // The URL is mirrored in a ref so the unmount cleanup can revoke it without a state update.
  const previewRef = useRef<string | null>(null)

  const replacePreview = useCallback((next: string | null) => {
    if (previewRef.current) URL.revokeObjectURL(previewRef.current)
    previewRef.current = next
    setPreviewUrl(next)
  }, [])

  // Leaving the page cancels a running upload and frees the preview.
  useEffect(
    () => () => {
      controller.current?.abort()
      if (previewRef.current) URL.revokeObjectURL(previewRef.current)
    },
    [],
  )

  const start = (file: File) => {
    if (isBusy(state)) return
    const isImage = isImageUpload(file)
    replacePreview(isImage ? URL.createObjectURL(file) : null)
    const abort = new AbortController()
    controller.current = abort
    dispatch({ type: 'start', file: { name: file.name, size: file.size, isImage } })
    upload.mutate(
      {
        file,
        docType,
        title: titleFromFile(file.name),
        signal: abort.signal,
        onProgress: ({ loaded, total }) => dispatch({ type: 'progress', loaded, total }),
        onUploaded: () => dispatch({ type: 'uploaded', at: Date.now() }),
      },
      {
        onSuccess: (doc) => {
          dispatch({ type: 'succeeded', doc })
          onUploadedRef.current?.(doc)
        },
        onError: (error) =>
          dispatch(
            isAbortError(error) ? { type: 'cancelled' } : { type: 'failed', failure: toUploadFailure(error) },
          ),
        onSettled: () => {
          controller.current = null
        },
      },
    )
  }

  const cancel = useCallback(() => controller.current?.abort(), [])
  const reset = useCallback(() => {
    dispatch({ type: 'reset' })
    replacePreview(null)
  }, [replacePreview])

  return { state, previewUrl, start, cancel, reset }
}
