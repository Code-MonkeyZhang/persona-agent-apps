/** Money and date text in the zh_CN forms of the reference app. */

import type { Kind } from "./types"

const WEEKDAYS = ["日", "一", "二", "三", "四", "五", "六"]

/** The name of each kind in the words of the reference app. */
export const KIND_TITLE: Record<Kind, string> = { expense: "支出", income: "收入" }

const grouped = (digits: number) =>
  new Intl.NumberFormat("zh-CN", { minimumFractionDigits: digits, maximumFractionDigits: 2 })

/** Grouped amount, two decimals only when they are not zero, signed by kind. */
export function formatted(minor: number, signed?: Kind | null): string {
  const sign = signed === "expense" ? "−" : signed === "income" ? "+" : ""
  return sign + grouped(minor % 100 === 0 ? 0 : 2).format(minor / 100)
}

/** Grouped amount with the yuan sign and two decimals. */
export function currency(minor: number): string {
  return "¥" + grouped(2).format(minor / 100)
}

/** Plain decimal without trailing zeros, the form the editor and CSV use. */
export function decimalString(minor: number): string {
  return String(minor / 100)
}

/** One decimal percent, such as 34.7%. */
export function percent(ratio: number): string {
  return `${(ratio * 100).toFixed(1)}%`
}

export function formatBytes(value: number): string {
  if (value <= 0) return "0 KB"
  const units = ["KB", "MB", "GB"]
  let size = value
  let unit = "B"
  for (const next of units) {
    if (size < 1000) break
    size /= 1000
    unit = next
  }
  return `${Math.round(size)} ${unit}`
}

const pad = (value: number) => String(value).padStart(2, "0")

export function dayKey(date: Date): string {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

export function yearLabel(date: Date): string {
  return `${date.getFullYear()}年`
}

/** 12/05 星期六, the day section header of the ledger list. */
export function dayHeaderLabel(date: Date): string {
  return `${pad(date.getMonth() + 1)}/${pad(date.getDate())} 星期${WEEKDAYS[date.getDay()]}`
}

export function timeLabel(date: Date): string {
  return `${pad(date.getHours())}:${pad(date.getMinutes())}`
}

export function shortDateTime(date: Date): string {
  return `${date.getFullYear()}年${date.getMonth() + 1}月${date.getDate()}日 ${timeLabel(date)}`
}

/** The value of a datetime-local input in local time. */
export function toInputValue(date: Date): string {
  return `${dayKey(date)}T${timeLabel(date)}`
}

export function fromInputValue(value: string): Date | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(value)
  if (!match) return null
  return new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]), Number(match[4]), Number(match[5]))
}

