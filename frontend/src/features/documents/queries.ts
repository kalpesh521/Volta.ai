import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { knowledgeApi, type DocType } from '@/api/endpoints/knowledge'
import { qk } from '@/api/queryKeys'

export function useDocuments() {
  return useQuery({ queryKey: qk.documents, queryFn: knowledgeApi.list })
}

export function useDocumentMutations() {
  const queryClient = useQueryClient()
  const invalidate = () => queryClient.invalidateQueries({ queryKey: qk.documents })
  return {
    upload: useMutation({
      mutationFn: ({ file, docType, title }: { file: File; docType: DocType; title: string }) =>
        knowledgeApi.upload(file, docType, title),
      onSuccess: invalidate,
    }),
    remove: useMutation({ mutationFn: (id: string) => knowledgeApi.remove(id), onSuccess: invalidate }),
  }
}
