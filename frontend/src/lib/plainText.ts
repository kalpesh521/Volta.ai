const DASH = /[\u2014\u2013]/

/**
 * Rewrites em and en dashes in generated text the way a person would write it: a numeric range becomes "to"
 * ("18:00–22:00" → "18:00 to 22:00"), a dash between words becomes a comma, and a dash before punctuation or at
 * either end is dropped. A string that is only a dash (an empty-value placeholder) is left alone.
 */
export function plainDashes(text: string): string {
  if (!DASH.test(text) || /^\s*[\u2014\u2013]\s*$/.test(text)) return text
  return text
    .replace(/(\d)\s*[\u2014\u2013]\s*(?=\d)/g, '$1 to ')
    .replace(/\s*[\u2014\u2013]+\s*(?=[.,;:!?)]|$)/g, '')
    .replace(/(^|[(\n])\s*[\u2014\u2013]+\s*/g, '$1')
    .replace(/\s*[\u2014\u2013]+\s*/g, ', ')
    .replace(/,(\s*,)+/g, ',')
}
