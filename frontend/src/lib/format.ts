const inr = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 })
const num = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 1 })

export const formatInr = (value: number) => inr.format(Math.round(value))

export const formatNumber = (value: number, digits = 1) =>
  new Intl.NumberFormat('en-IN', { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(
    value,
  )

export const formatCompact = (value: number) => num.format(value)
