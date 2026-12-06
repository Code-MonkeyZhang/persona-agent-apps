/** Calendar windows in the device's local time zone. Weeks start on Monday. */

import type { Period } from "./types"

export function startOfDay(date: Date): Date {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate())
}

export function startOfMonth(date: Date): Date {
  return new Date(date.getFullYear(), date.getMonth(), 1)
}

export function addMonths(date: Date, months: number): Date {
  return new Date(date.getFullYear(), date.getMonth() + months, 1)
}

export function addYears(date: Date, years: number): Date {
  return new Date(date.getFullYear() + years, date.getMonth(), 1)
}

/** [start, end) of the month containing the anchor. */
export function monthWindow(anchor: Date): [Date, Date] {
  const start = startOfMonth(anchor)
  return [start, addMonths(start, 1)]
}

/** [start, end) of the week, month or year containing the anchor. */
export function periodWindow(anchor: Date, period: Period): [Date, Date] {
  if (period === "week") {
    const day = startOfDay(anchor)
    const start = new Date(day.getFullYear(), day.getMonth(), day.getDate() - ((day.getDay() + 6) % 7))
    return [start, new Date(start.getFullYear(), start.getMonth(), start.getDate() + 7)]
  }
  if (period === "year") {
    const start = new Date(anchor.getFullYear(), 0, 1)
    return [start, new Date(anchor.getFullYear() + 1, 0, 1)]
  }
  return monthWindow(anchor)
}

export function shiftPeriod(anchor: Date, period: Period, steps: number): Date {
  if (period === "week") return new Date(anchor.getFullYear(), anchor.getMonth(), anchor.getDate() + steps * 7)
  if (period === "year") return addYears(anchor, steps)
  return addMonths(anchor, steps)
}

export function toIso(date: Date): string {
  return date.toISOString()
}

export function periodTitle(start: Date, end: Date, period: Period): string {
  const last = new Date(end.getFullYear(), end.getMonth(), end.getDate() - 1)
  if (period === "week") return `${start.getFullYear()}年${start.getMonth() + 1}月${start.getDate()}日–${last.getMonth()}月${last.getDate()}日`
  if (period === "year") return `${start.getFullYear()}年`
  return `${start.getFullYear()}年${start.getMonth() + 1}月`
}
