/**
 * Copy for the auth screens (/login, /register, /forgot-password, /reset-password, /verify-email, /auth/callback)
 * and their split-screen layout. Server error messages are shown as the API sends them; only frontend fallbacks live
 * here. Titles are kept short on purpose: /login and /register must fit one viewport without scrolling.
 */

/** Zod messages for the auth forms (also reused by the contact form's email field). */
export type AuthValidationCopy = {
  emailRequired: string
  emailInvalid: string
  passwordRequired: string
  passwordTooShort: string
  passwordTooLong: string
  nameRequired: string
  nameTooLong: string
  termsRequired: string
  passwordsMismatch: string
  voltaPasswordRequired: string
}

export type AuthAsideCopy = { title: string; body: string }

/** Labels for the five password-strength levels, weakest first. */
export type PasswordStrengthLabels = [string, string, string, string, string]

export type AuthCopy = {
  layout: {
    homeLabel: string
    asideLabel: string
    defaultAside: AuthAsideCopy
    stats: { solarNow: string; battery: string; savedToday: string }
    principles: { realNumbers: string; yourSaySo: string }
  }
  common: {
    emailLabel: string
    emailPlaceholder: string
    passwordLabel: string
    passwordHint: string
    or: string
    continueWithGoogle: string
    backToSignIn: string
    sendNewLink: string
    checkInbox: string
    linkExpired: string
  }
  login: {
    eyebrow: string
    title: string
    subtitle: string
    emailPlaceholder: string
    passwordPlaceholder: string
    remember: string
    forgot: string
    submit: string
    failed: string
    newHere: string
    createAccount: string
  }
  register: {
    aside: AuthAsideCopy
    eyebrow: string
    title: string
    nameLabel: string
    namePlaceholder: string
    passwordPlaceholder: string
    termsBefore: string
    terms: string
    termsJoin: string
    privacy: string
    termsAfter: string
    submit: string
    googleLabel: string
    emailTaken: string
    failed: string
    haveAccount: string
    signIn: string
  }
  passwordStrength: PasswordStrengthLabels
  forgot: {
    eyebrow: string
    title: string
    subtitle: string
    sentBefore: string
    sentAfter: string
    resend: string
    submit: string
  }
  reset: {
    eyebrow: string
    title: string
    doneTitle: string
    doneBody: string
    expiredBody: string
    newPasswordLabel: string
    confirmLabel: string
    submit: string
    signIn: string
  }
  verify: {
    eyebrow: string
    verifying: string
    verified: string
    continue: string
    expiredBody: string
    sentBody: string
    linkSent: string
    signInToResend: string
  }
  callback: {
    linkEyebrow: string
    linkTitle: string
    linkSubtitle: string
    voltaPasswordLabel: string
    linkSubmit: string
    eyebrow: string
    pendingTitle: string
    failedTitle: string
    errors: { invalidState: string; invalidToken: string; generic: string; unfinished: string }
  }
  validation: AuthValidationCopy
}

export const authContent: AuthCopy = {
  layout: {
    homeLabel: 'Volta home',
    asideLabel: 'About Volta',
    defaultAside: {
      title: 'Your sun, fully understood.',
      body: 'Real numbers. Clear answers. Control stays with you.',
    },
    stats: { solarNow: 'Solar now', battery: 'Battery', savedToday: 'Saved today' },
    principles: {
      realNumbers: 'Real numbers, never guesses',
      yourSaySo: 'Nothing switches without your say-so',
    },
  },
  common: {
    emailLabel: 'Email address',
    emailPlaceholder: 'Enter your email',
    passwordLabel: 'Password',
    passwordHint: 'At least 8 characters.',
    or: 'or',
    continueWithGoogle: 'Continue with Google',
    backToSignIn: 'Back to sign in',
    sendNewLink: 'Send a new link',
    checkInbox: 'Check your inbox.',
    linkExpired: 'This link has expired.',
  },
  login: {
    eyebrow: 'Welcome back',
    title: 'Your sun is waiting.',
    subtitle: 'Sign in to understand and manage your home energy.',
    emailPlaceholder: 'you@example.com',
    passwordPlaceholder: 'Enter your password',
    remember: 'Keep me signed in',
    forgot: 'Forgot password?',
    submit: 'Sign in',
    failed: 'Unable to sign in right now.',
    newHere: 'New to Volta?',
    createAccount: 'Create an account',
  },
  register: {
    aside: {
      title: 'Set up your sun in 3 minutes.',
      body: 'Live monitoring, plain answers and safe automation.',
    },
    eyebrow: 'Create your account',
    title: 'Let your sun think for you.',
    nameLabel: 'Full name',
    namePlaceholder: 'Enter your name',
    passwordPlaceholder: 'Create a password',
    termsBefore: 'I agree to the ',
    terms: 'Terms',
    termsJoin: ' and ',
    privacy: 'Privacy Policy',
    termsAfter: '.',
    submit: 'Create account',
    googleLabel: 'Sign up with Google',
    emailTaken: 'This email already has an account. Sign in instead.',
    failed: 'Could not create your account.',
    haveAccount: 'Already have an account?',
    signIn: 'Sign in',
  },
  passwordStrength: ['Too weak', 'Weak', 'Fair', 'Good', 'Strong'],
  forgot: {
    eyebrow: 'Reset password',
    title: 'Forgot your password?',
    subtitle: 'Enter your email and we’ll send you a secure link to set a new one.',
    sentBefore: 'If an account exists for ',
    sentAfter: ', a reset link is on its way. It expires in 30 minutes.',
    resend: 'Resend link',
    submit: 'Send reset link',
  },
  reset: {
    eyebrow: 'Reset password',
    title: 'Choose a new password.',
    doneTitle: 'Password updated.',
    doneBody: 'You can sign in with your new password now.',
    expiredBody: 'Reset links work once and expire after 30 minutes.',
    newPasswordLabel: 'New password',
    confirmLabel: 'Confirm password',
    submit: 'Update password',
    signIn: 'Sign in',
  },
  verify: {
    eyebrow: 'Verify email',
    verifying: 'Verifying your email…',
    verified: 'Email verified.',
    continue: 'Continue',
    expiredBody: 'Verification links work once and expire. Request a fresh one below.',
    sentBody: 'We sent a verification link to your email. Open it on this device to confirm your address.',
    linkSent: 'Link sent',
    signInToResend: 'Sign in to request a new link',
  },
  callback: {
    linkEyebrow: 'Link your Google account',
    linkTitle: 'Confirm it’s you.',
    linkSubtitle: 'An account with this email already exists. Enter its password to link Google sign-in.',
    voltaPasswordLabel: 'Volta password',
    linkSubmit: 'Link and continue',
    eyebrow: 'Google sign-in',
    pendingTitle: 'Signing you in…',
    failedTitle: 'Sign-in didn’t finish.',
    errors: {
      invalidState: 'The sign-in request expired. Please try again.',
      invalidToken: 'Google could not verify this sign-in. Please try again.',
      generic: 'Google sign-in failed.',
      unfinished: 'We could not finish signing you in.',
    },
  },
  validation: {
    emailRequired: 'Enter your email address',
    emailInvalid: 'Enter a valid email address',
    passwordRequired: 'Enter your password',
    passwordTooShort: 'Use at least 8 characters',
    passwordTooLong: 'Use at most 128 characters',
    nameRequired: 'Enter your name',
    nameTooLong: 'Use at most 100 characters',
    termsRequired: 'Please accept the terms to continue',
    passwordsMismatch: 'Passwords do not match',
    voltaPasswordRequired: 'Enter your Volta password',
  },
}
