import { createAsyncThunk, createSlice, type PayloadAction } from '@reduxjs/toolkit'
import { authApi, type User } from '@/api/endpoints/auth'
import { ApiError } from '@/api/errors'

export type AuthStatus = 'unknown' | 'authenticated' | 'anonymous'

type AuthState = { status: AuthStatus; accessToken: string | null; user: User | null }

const initialState: AuthState = { status: 'unknown', accessToken: null, user: null }

export const bootstrapSession = createAsyncThunk('auth/bootstrap', async (_, { dispatch }) => {
  try {
    const { access_token } = await authApi.refresh()
    dispatch(tokenReceived(access_token))
    return await authApi.me()
  } catch {
    return null
  }
})

type Credentials = { email: string; password: string; remember: boolean }

export const login = createAsyncThunk<User, Credentials, { rejectValue: string }>(
  'auth/login',
  async (credentials, { dispatch, rejectWithValue }) => {
    try {
      const { access_token } = await authApi.login(credentials)
      dispatch(tokenReceived(access_token))
      return await authApi.me()
    } catch (error) {
      return rejectWithValue(error instanceof ApiError ? error.message : 'Unable to sign in right now.')
    }
  },
)

export const completeExternalLogin = createAsyncThunk(
  'auth/external',
  async (accessToken: string | null, { dispatch }) => {
    const token = accessToken ?? (await authApi.refresh()).access_token
    dispatch(tokenReceived(token))
    return authApi.me()
  },
)

export const logout = createAsyncThunk('auth/logout', async () => {
  await authApi.logout().catch(() => undefined)
})

const authSlice = createSlice({
  name: 'auth',
  initialState,
  reducers: {
    tokenReceived: (state, action: PayloadAction<string>) => {
      state.accessToken = action.payload
    },
    userUpdated: (state, action: PayloadAction<User>) => {
      state.user = action.payload
    },
    sessionEnded: () => ({ ...initialState, status: 'anonymous' as const }),
  },
  extraReducers: (builder) => {
    builder
      .addCase(bootstrapSession.fulfilled, (state, action) => {
        state.user = action.payload
        state.status = action.payload ? 'authenticated' : 'anonymous'
        if (!action.payload) state.accessToken = null
      })
      .addCase(login.fulfilled, (state, action) => {
        state.user = action.payload
        state.status = 'authenticated'
      })
      .addCase(completeExternalLogin.fulfilled, (state, action) => {
        state.user = action.payload
        state.status = 'authenticated'
      })
      .addCase(logout.fulfilled, () => ({ ...initialState, status: 'anonymous' as const }))
  },
  selectors: {
    selectAuthStatus: (state) => state.status,
    selectUser: (state) => state.user,
    selectAccessToken: (state) => state.accessToken,
  },
})

export const { tokenReceived, userUpdated, sessionEnded } = authSlice.actions
export const { selectAuthStatus, selectUser, selectAccessToken } = authSlice.selectors
export default authSlice
