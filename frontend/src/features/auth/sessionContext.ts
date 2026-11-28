import { createContext, use } from 'react'

export type SessionApi = { signOut: () => Promise<void> }

export const SessionContext = createContext<SessionApi | null>(null)

export function useSession() {
  const session = use(SessionContext)
  if (!session) throw new Error('useSession must be used inside <SessionProvider>')
  return session
}
