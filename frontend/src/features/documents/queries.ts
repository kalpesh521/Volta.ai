import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { knowledgeApi, type DocType } from '@/api/endpoints/knowledge'
import { qk } from '@/api/queryKeys'
import { useHousehold } from '@/features/household/useHousehold'

/** The active home's documents, plus older ones that are not tied to a home. Bills and Documents share it. */
export function useDocuments() {
  const householdId = useHousehold()
  return useQuery({ queryKey: qk.documents(householdId), queryFn: () => knowledgeApi.list(householdId) })
}

export function useDocumentMutations() {
  const queryClient = useQueryClient()
  const householdId = useHousehold()
  // A document without a home shows under every home, so refresh every home's list.
  const invalidate = () => queryClient.invalidateQueries({ queryKey: qk.documentsAll })
  return {
    upload: useMutation({
      mutationFn: ({ file, docType, title }: { file: File; docType: DocType; title: string }) =>
        knowledgeApi.upload(file, docType, title, householdId),
      onSuccess: invalidate,
    }),
    remove: useMutation({ mutationFn: (id: string) => knowledgeApi.remove(id), onSuccess: invalidate }),
  }
}
