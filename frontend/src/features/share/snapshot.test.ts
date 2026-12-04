import { describe, expect, it } from 'vitest'
import { columns, customEntries, entries, formatValue, humanize } from './snapshot'

describe('snapshot formatting', () => {
  it('humanizes keys, keeping 8D acronyms', () => {
    expect(humanize('root_cause_summary')).toBe('Root cause summary')
    expect(humanize('d4_notes')).toBe('D4 notes')
    expect(humanize('')).toBe('')
  })

  it('formats values the way a customer reads them', () => {
    expect(formatValue(true)).toBe('Yes')
    expect(formatValue(false)).toBe('No')
    expect(formatValue(null)).toBe('—')
    expect(formatValue('')).toBe('—')
    expect(formatValue([])).toBe('—')
    expect(formatValue(['a', 'b'])).toBe('a, b')
    expect(formatValue(12)).toBe('12')
    expect(formatValue('in_progress')).toBe('In progress')
    expect(formatValue('Worn tool, replaced.')).toBe('Worn tool, replaced.') // sentences are untouched
    expect(formatValue({ nested: 1 })).toBeNull() // objects are not printed
  })

  it('lists only filled, printable fields of a one-record section', () => {
    const out = entries({ root_cause: 'Worn tool', notes: '', created_at: '2026-01-01', owner_name: 'Ann', custom_data: { x: 1 }, nested: { a: 1 } })
    expect(out).toEqual([{ label: 'Root cause', value: 'Worn tool' }, { label: 'Owner', value: 'Ann' }])
    expect(entries(undefined)).toEqual([])
  })

  it('builds table columns from keys that have a value in at least one row', () => {
    const cols = columns([{ description: 'Sort stock', scope: '', responsible_name: null }, { description: 'Quarantine', scope: 'Line 2' }])
    expect(cols.map((c) => c.key)).toEqual(['description', 'scope'])
    expect(columns([])).toEqual([])
  })

  it('prints only custom fields flagged for the PDF, in their saved order, with their saved labels', () => {
    const schema = { a: { label: 'Second', show_in_pdf: true, sort_order: 2 }, b: { label: 'Hidden', show_in_pdf: false }, c: { label: 'First', show_in_pdf: true, sort_order: 1 } }
    const out = customEntries({ values: { a: 'x', b: 'y', c: true, gone: 'z' }, schema })
    expect(out).toEqual([{ label: 'First', value: 'Yes' }, { label: 'Second', value: 'x' }])
    expect(customEntries(undefined)).toEqual([])
  })
})
