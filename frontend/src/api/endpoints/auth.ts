import { buildUrl, request } from '../http'

export type User = {
  id: string
  name: string
  email: string
  is_active: boolean
  email_verified: boolean
  email_reports_enabled: boolean
  created_at: string
}

export type AccessToken = { access_token: string; token_type: string }
export type EmailPreferences = { reports: boolean; email_verified: boolean }

const COOKIE_TRANSPORT = { 'X-Auth-Transport': 'cookie' }

export const authApi = {
  login: (body: { email: string; password: string; remember: boolean }) =>
    request<AccessToken>('/auth/login', { method: 'POST', body, auth: false, headers: COOKIE_TRANSPORT }),
  refresh: () =>
    request<AccessToken>('/auth/refresh', { method: 'POST', auth: false, headers: COOKIE_TRANSPORT }),
  logout: () => request<void>('/auth/logout', { method: 'POST', auth: false, headers: COOKIE_TRANSPORT }),
  signup: (body: { name: string; email: string; password: string }) =>
    request<User>('/auth/signup', { method: 'POST', body, auth: false }),
  me: () => request<User>('/auth/me'),
  requestPasswordReset: (email: string) =>
    request<void>('/auth/password-reset/request', { method: 'POST', body: { email }, auth: false }),
  confirmPasswordReset: (token: string, newPassword: string) =>
    request<void>('/auth/password-reset/confirm', {
      method: 'POST',
      body: { token, new_password: newPassword },
      auth: false,
    }),
  requestEmailVerification: () => request<void>('/auth/email-verification/request', { method: 'POST' }),
  confirmEmailVerification: (token: string) =>
    request<void>('/auth/email-verification/confirm', { method: 'POST', body: { token }, auth: false }),
  emailPreferences: () => request<EmailPreferences>('/auth/me/email-preferences'),
  updateEmailPreferences: (reports: boolean) =>
    request<EmailPreferences>('/auth/me/email-preferences', { method: 'PUT', body: { reports } }),
  confirmGoogleLink: (linkToken: string, password: string) =>
    request<{ access_token: string }>('/auth/google/link-confirm', {
      method: 'POST',
      body: { link_token: linkToken, password },
      auth: false,
    }),
  googleLoginUrl: () => buildUrl('/auth/google/login'),
}
