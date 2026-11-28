import type { ReactNode } from 'react'
import { SessionContext, type SessionApi } from './sessionContext'

export function SessionProvider({ value, children }: { value: SessionApi; children: ReactNode }) {
  return <SessionContext value={value}>{children}</SessionContext>
}
