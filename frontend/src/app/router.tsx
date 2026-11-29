import { createBrowserRouter, type RouteObject } from 'react-router'
import { RedirectIfAuthed, RequireAdmin, RequireAuth, RequireOnboarded } from '@/features/auth/guards'
import { RouteError } from './RouteError'

const page = (load: () => Promise<{ default: React.ComponentType }>): Pick<RouteObject, 'lazy'> => ({
  lazy: async () => ({ Component: (await load()).default }),
})

export const router = createBrowserRouter([
  { path: '/', ...page(() => import('@/features/landing/LandingPage')), errorElement: <RouteError /> },
  { path: '/contact', ...page(() => import('@/features/support/ContactPage')), errorElement: <RouteError /> },
  {
    path: '/how-it-works',
    ...page(() => import('@/features/marketing/pages/HowItWorksPage')),
    errorElement: <RouteError />,
  },
  {
    path: '/suryaa',
    ...page(() => import('@/features/marketing/pages/SuryaaPage')),
    errorElement: <RouteError />,
  },
  {
    path: '/safety',
    ...page(() => import('@/features/marketing/pages/SafetyPage')),
    errorElement: <RouteError />,
  },
  {
    path: '/installers',
    ...page(() => import('@/features/marketing/pages/InstallersPage')),
    errorElement: <RouteError />,
  },
  {
    path: '/pricing',
    ...page(() => import('@/features/marketing/pages/PricingPage')),
    errorElement: <RouteError />,
  },
  {
    errorElement: <RouteError />,
    children: [
      {
        element: <RedirectIfAuthed />,
        children: [
          { path: '/login', ...page(() => import('@/pages/auth/LoginPage')) },
          { path: '/register', ...page(() => import('@/pages/auth/RegisterPage')) },
          { path: '/forgot-password', ...page(() => import('@/pages/auth/ForgotPasswordPage')) },
        ],
      },
      { path: '/reset-password', ...page(() => import('@/pages/auth/ResetPasswordPage')) },
      { path: '/verify-email', ...page(() => import('@/pages/auth/VerifyEmailPage')) },
      { path: '/auth/callback', ...page(() => import('@/pages/auth/AuthCallbackPage')) },
      {
        element: <RequireAuth />,
        children: [
          { path: '/onboarding/:step?', ...page(() => import('@/pages/onboarding/OnboardingPage')) },
          {
            element: <RequireOnboarded />,
            children: [
              {
                path: '/app',
                lazy: async () => ({ Component: (await import('@/layouts/AppShell')).AppShell }),
                children: [
                  { index: true, ...page(() => import('@/pages/app/OverviewPage')) },
                  { path: 'flow', ...page(() => import('@/pages/app/LiveFlowPage')) },
                  { path: 'suryaa', ...page(() => import('@/pages/app/SuryaaPage')) },
                  { path: 'insights', ...page(() => import('@/pages/app/InsightsPage')) },
                  { path: 'bills', ...page(() => import('@/pages/app/BillsPage')) },
                  { path: 'bills/what-if', ...page(() => import('@/pages/app/WhatIfPage')) },
                  { path: 'recommendations', ...page(() => import('@/pages/app/RecommendationsPage')) },
                  { path: 'automation', ...page(() => import('@/pages/app/AutomationPage')) },
                  { path: 'automation/new', ...page(() => import('@/pages/app/RuleBuilderPage')) },
                  { path: 'alerts', ...page(() => import('@/pages/app/AlertsPage')) },
                  { path: 'alerts/outage', ...page(() => import('@/pages/app/OutagePage')) },
                  { path: 'reports', ...page(() => import('@/pages/app/ReportsPage')) },
                  { path: 'documents', ...page(() => import('@/pages/app/DocumentsPage')) },
                  {
                    path: 'settings',
                    lazy: async () => ({
                      Component: (await import('@/pages/app/settings/SettingsLayout')).default,
                    }),
                    children: [
                      { index: true, ...page(() => import('@/pages/app/settings/ProfileSettings')) },
                      { path: 'tariff', ...page(() => import('@/pages/app/settings/TariffSettings')) },
                      {
                        path: 'notifications',
                        ...page(() => import('@/pages/app/settings/NotificationSettings')),
                      },
                      { path: 'access', ...page(() => import('@/pages/app/settings/AccessSettings')) },
                    ],
                  },
                  {
                    element: <RequireAdmin />,
                    children: [{ path: 'admin', ...page(() => import('@/pages/app/AdminPage')) }],
                  },
                  { path: '*', ...page(() => import('@/pages/NotFoundPage')) },
                ],
              },
            ],
          },
        ],
      },
      { path: '*', ...page(() => import('@/pages/NotFoundPage')) },
    ],
  },
])
