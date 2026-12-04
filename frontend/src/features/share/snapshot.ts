/** Turning the frozen 8D snapshot (JSON) into something a customer can read. Pure functions, unit tested. */
import { shortDate } from '@/lib/format'

export type Json = Record<string, unknown>

/** Bookkeeping fields that mean nothing to a customer. (The server already strips ids and versions.) */
const HIDDEN = new Set(['created_at', 'updated_at', 'deleted_at', 'custom_data', 'custom_schema', 'report', 'company', 'sort_order', 'ip_address'])

const ACRONYMS: Record<string, string> = { d0: 'D0', d1: 'D1', d2: 'D2', d3: 'D3', d4: 'D4', d5: 'D5', d6: 'D6', d7: 'D7', d8: 'D8', '8d': '8D', ok: 'OK', id: 'ID' }

/** "root_cause_summary" -> "Root cause summary". */
export function humanize(key: string): string {
  const words = key.split('_').filter(Boolean).map((w) => ACRONYMS[w.toLowerCase()] ?? w.toLowerCase())
  const text = words.join(' ')
  return text ? text[0].toUpperCase() + text.slice(1) : key
}

export const isEmpty = (v: unknown) => v === null || v === undefined || v === '' || (Array.isArray(v) && v.length === 0)

/** Display text for one value, or null for something we do not print (nested objects). */
export function formatValue(v: unknown): string | null {
  if (isEmpty(v)) return '—'
  if (typeof v === 'boolean') return v ? 'Yes' : 'No'
  if (typeof v === 'number') return String(v)
  if (typeof v === 'string') return /^\d{4}-\d{2}-\d{2}(T|$)/.test(v) ? shortDate(v) : humanizeChoice(v)
  if (Array.isArray(v)) return v.every((x) => typeof x !== 'object') ? v.map(String).join(', ') : null
  return null
}

/** Short enum-like values ("not_started", "in_progress") read better spaced; sentences are left alone. */
function humanizeChoice(s: string): string {
  return /^[a-z]+(_[a-z]+)+$/.test(s) ? humanize(s) : s
}

/** Label/value pairs worth showing for a one-record section. Empty values are skipped. */
export function entries(obj: Json | undefined): { label: string; value: string }[] {
  if (!obj) return []
  const out: { label: string; value: string }[] = []
  for (const [k, v] of Object.entries(obj)) {
    if (HIDDEN.has(k) || isEmpty(v)) continue
    const text = formatValue(v)
    if (text !== null) out.push({ label: humanize(k.replace(/_name$/, '')), value: text })
  }
  return out
}

/** Columns for a list of rows: every key that has a value in at least one row. */
export function columns(rows: Json[] | undefined): { key: string; label: string }[] {
  const seen = new Map<string, string>()
  for (const r of rows ?? []) for (const [k, v] of Object.entries(r)) if (!HIDDEN.has(k) && !isEmpty(v) && formatValue(v) !== null && !seen.has(k)) seen.set(k, humanize(k.replace(/_name$/, '')))
  return [...seen].map(([key, label]) => ({ key, label }))
}

type Schema = Record<string, { label?: string; show_in_pdf?: boolean; sort_order?: number }>
/** Custom fields the company flagged for the PDF, using the definitions saved with the values. */
export function customEntries(block: { values?: Json; schema?: Schema } | undefined): { label: string; value: string }[] {
  if (!block) return []
  const schema = block.schema ?? {}
  return Object.entries(block.values ?? {})
    .filter(([k]) => schema[k]?.show_in_pdf)
    .sort((a, b) => (schema[a[0]].sort_order ?? 0) - (schema[b[0]].sort_order ?? 0))
    .map(([k, v]) => ({ label: schema[k].label ?? humanize(k), value: formatValue(v) ?? '—' }))
}
