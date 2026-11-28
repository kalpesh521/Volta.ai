import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { Provider } from 'react-redux'
import { QueryClientProvider } from '@tanstack/react-query'
import { makeStore } from '@/app/store'
import { queryClient } from '@/app/queryClient'
import { installSession } from '@/features/auth/session'
import App from './App'
import './styles/index.css'

const root = document.getElementById('root')
if (!root) throw new Error('Root element missing')

const store = makeStore()
const session = installSession(store, queryClient)

createRoot(root).render(
  <StrictMode>
    <Provider store={store}>
      <QueryClientProvider client={queryClient}>
        <App session={session} />
      </QueryClientProvider>
    </Provider>
  </StrictMode>,
)
