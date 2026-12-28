/** A stored value as a person reads it. */
export function show(field: string, value: string | null): string {
  if (value === null) return 'empty'
  if (field === 'budget') return `$${Number(value).toLocaleString('en-US')}`
  if (field === 'close_date') return day(value)
  return value
}

/** Only the date counts, so the reader's time zone must not move it. */
export function day(date: string): string {
  return new Date(`${date.slice(0, 10)}T00:00:00Z`).toLocaleDateString('en-US', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    timeZone: 'UTC',
  })
}
