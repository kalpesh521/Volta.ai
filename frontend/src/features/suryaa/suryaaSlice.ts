import { createAsyncThunk, createSlice, nanoid, type PayloadAction } from '@reduxjs/toolkit'
import type { ActionProposal, SupervisorResponse } from '@/api/endpoints/assistant'
import { errorMessage } from '@/api/errors'
import { sessionEnded } from '@/features/auth/authSlice'
import { streamAsk } from './stream'

export type UserTurn = { id: string; role: 'user'; text: string; at: string }
export type AssistantTurn = {
  id: string
  role: 'assistant'
  status: 'thinking' | 'done' | 'error'
  stages: string[]
  response?: SupervisorResponse
  error?: string
  at: string
}
export type ChatTurn = UserTurn | AssistantTurn

type SuryaaState = { conversationId: string | null; turns: ChatTurn[]; pending: boolean }

const initialState: SuryaaState = { conversationId: null, turns: [], pending: false }

type RootLike = { suryaa: SuryaaState; household: { activeId: string | null } }

export const askSuryaa = createAsyncThunk<
  SupervisorResponse,
  string,
  { state: RootLike; rejectValue: string }
>('suryaa/ask', async (question, { getState, dispatch, rejectWithValue, signal, requestId }) => {
  const { suryaa, household } = getState()
  try {
    return await streamAsk({
      question,
      conversationId: suryaa.conversationId,
      householdId: household.activeId,
      signal,
      onStatus: (message) => dispatch(stageReceived({ id: requestId, message })),
    })
  } catch (error) {
    return rejectWithValue(errorMessage(error, 'Suryaa could not answer right now.'))
  }
})

const findAssistant = (state: SuryaaState, id: string) =>
  state.turns.find((turn): turn is AssistantTurn => turn.role === 'assistant' && turn.id === id)

const suryaaSlice = createSlice({
  name: 'suryaa',
  initialState,
  reducers: {
    stageReceived: (state, action: PayloadAction<{ id: string; message: string }>) => {
      const turn = findAssistant(state, action.payload.id)
      if (turn && turn.stages.at(-1) !== action.payload.message) turn.stages.push(action.payload.message)
    },
    proposalUpdated: (state, action: PayloadAction<ActionProposal>) => {
      for (const turn of state.turns) {
        if (
          turn.role === 'assistant' &&
          turn.response?.proposal?.proposal_id === action.payload.proposal_id
        ) {
          turn.response.proposal = action.payload
        }
      }
    },
    conversationStarted: () => initialState,
    conversationLoaded: (state, action: PayloadAction<{ id: string; turns: ChatTurn[] }>) => {
      state.conversationId = action.payload.id
      state.turns = action.payload.turns
      state.pending = false
    },
  },
  extraReducers: (builder) => {
    builder
      .addCase(askSuryaa.pending, (state, action) => {
        const at = new Date().toISOString()
        state.pending = true
        state.turns.push({ id: nanoid(), role: 'user', text: action.meta.arg, at })
        state.turns.push({ id: action.meta.requestId, role: 'assistant', status: 'thinking', stages: [], at })
      })
      .addCase(askSuryaa.fulfilled, (state, action) => {
        const turn = findAssistant(state, action.meta.requestId)
        state.pending = false
        state.conversationId = action.payload.conversation_id ?? state.conversationId
        if (turn) {
          turn.status = 'done'
          turn.response = action.payload
        }
      })
      .addCase(askSuryaa.rejected, (state, action) => {
        const turn = findAssistant(state, action.meta.requestId)
        state.pending = false
        if (turn) {
          turn.status = 'error'
          turn.error = action.payload ?? 'Suryaa could not answer right now.'
        }
      })
      .addCase(sessionEnded, () => initialState)
  },
  selectors: {
    selectTurns: (state) => state.turns,
    selectSuryaaPending: (state) => state.pending,
    selectConversationId: (state) => state.conversationId,
  },
})

export const { stageReceived, proposalUpdated, conversationStarted, conversationLoaded } = suryaaSlice.actions
export const { selectTurns, selectSuryaaPending, selectConversationId } = suryaaSlice.selectors
export default suryaaSlice
