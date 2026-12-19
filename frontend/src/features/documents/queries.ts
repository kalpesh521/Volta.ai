import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { knowledgeApi, type DocType } from '@/api/endpoints/knowledge'
import { qk } from '@/api/queryKeys'
import type { UploadCallbacks } from '@/api/uploadProgress'
import { useHousehold } from '@/features/household/useHousehold'

/** The active home's documents, plus older ones that are not tied to a home. The Bills & documents page reads it. */
export function useDocuments() {
  const householdId = useHousehold()
  return useQuery({ queryKey: qk.documents(householdId), queryFn: () => knowledgeApi.list(householdId) })
}

export type UploadVariables = UploadCallbacks & { file: File; docType: DocType; title: string; signal?: AbortSignal }

export function useDocumentMutations() {
  const queryClient = useQueryClient()
  const householdId = useHousehold()
  // A document without a home shows under every home, so refresh every home's list.
  const invalidate = () => queryClient.invalidateQueries({ queryKey: qk.documentsAll })
  return {
    upload: useMutation({
      mutationFn: ({ file, docType, title, ...options }: UploadVariables) =>
        knowledgeApi.upload(file, docType, title, householdId, options),
      onSuccess: invalidate,
    }),
    remove: useMutation({ mutationFn: (id: string) => knowledgeApi.remove(id), onSuccess: invalidate }),
  }
}
