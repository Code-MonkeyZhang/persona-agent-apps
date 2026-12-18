/** Turning a card into what is shown: its tags, its colors, its short code and its text. */

import type { Board, Card, Field, Option, Status } from "./types"

const HOSTS: Record<string, string> = {
  "youtube.com": "YouTube",
  "www.youtube.com": "YouTube",
  "youtu.be": "YouTube",
  "www.bilibili.com": "哔哩哔哩",
  "mp.weixin.qq.com": "微信公众号",
  "zhuanlan.zhihu.com": "知乎专栏",
  "x.com": "X",
  "twitter.com": "X",
  "arxiv.org": "arXiv",
  "www.arxiv.org": "arXiv",
}

/** The filter value that stands for cards with nothing set in a field. */
export const UNSET = "__none__"

/** The column a board opens on. The task board opens on the work in progress. */
const OPEN_ON: Partial<Record<Board["key"], string>> = { task: "In progress" }

export interface Tag {
  text: string
  tint: string
  ink: string
  outline?: boolean
  dashed?: boolean
  /** The tag names the field the colored bar of the card already shows. */
  bar?: boolean
}

const text = (value: unknown): string | null => (typeof value === "string" && value.trim() ? value : null)

/** The status a board opens on: the one it is known to work in, else the first of its swipe line. */
export function openStatus(board: Board): string | null {
  const preferred = OPEN_ON[board.key]
  const line = mainlineOf(board)
  return (preferred && line.some((status) => status.name === preferred) ? preferred : line[0]?.name) ?? null
}

/** A link only when it is a full http or https address. */
export function safeUrl(value: unknown): string | null {
  const raw = text(value)
  if (!raw) return null
  try {
    const url = new URL(raw)
    return url.protocol === "http:" || url.protocol === "https:" ? url.href : null
  } catch {
    return null
  }
}

/** The site a link points at, by the name it is known under, or by its domain. */
export function hostOf(value: unknown): string | null {
  const raw = text(value)
  if (!raw) return null
  try {
    const host = new URL(raw).hostname
    return HOSTS[host] ?? host.replace(/^www\./, "")
  } catch {
    return null
  }
}

/** The number a card shows next to its title. */
export function shortCode(board: Board, card: Card): string {
  const number = card.code.slice(card.code.indexOf("#") + 1)
  return board.idKind === "section" ? number : `#${number}`
}

/** The option of a field that a value names, by value or by label. */
export function optionOf(field: Field, value: unknown): Option | null {
  if (typeof value !== "string") return null
  const wanted = value.trim().toLowerCase()
  return field.options.find((option) => option.value.toLowerCase() === wanted || option.label.toLowerCase() === wanted) ?? null
}

/** The value a filter selects, which is the stored value of an option or the marker for unset. */
export function filterValue(field: Field, value: unknown): string | null {
  if (value === null || value === undefined || value === "") return null
  return optionOf(field, value)?.value ?? String(value)
}

/** How a value of a field is drawn as a tag. */
export function tagOf(field: Field, value: unknown): Tag {
  const option = optionOf(field, value)
  if (!option) return { text: field.noneLabel, tint: "#ffffff", ink: "#a1a1aa", dashed: true }
  return { text: option.label, tint: option.tint, ink: option.ink, outline: option.tint.toLowerCase() === "#ffffff" }
}

/** The colored bar on the left edge of a card, by the field the board names. */
export function barColor(board: Board, card: Card): string | null {
  const field = board.fields.find((candidate) => candidate.key === board.colorField)
  if (!field) return null
  const value = card.fields[field.key]
  return (typeof value === "string" && optionOf(field, value)?.color) || "#d4d4d8"
}

/**
 * The tags of a card: every enum it carries, the one that colors its bar first.
 * A value that is not set is shown as a dashed tag, so an untriaged card can be told apart.
 */
export function cardTags(board: Board, card: Card, hideUnset = false): Tag[] {
  return [...board.fields]
    .sort((a, b) => Number(b.key === board.colorField) - Number(a.key === board.colorField))
    .filter((field) => field.kind === "enum")
    .map((field) => ({ ...tagOf(field, card.fields[field.key]), bar: field.key === board.colorField || undefined }))
    // A narrow panel drops the dashed tags first, so the values that are set stay on show.
    .filter((tag) => !hideUnset || !tag.dashed)
}

/** Opens a link outside the panel, the way the open link of a card does. */
export function openExternal(url: string): void {
  const anchor = document.createElement("a")
  anchor.href = url
  anchor.target = "_blank"
  anchor.rel = "noopener noreferrer"
  anchor.click()
}

/** The gray text at the end of a tag row, for what a study section carries beyond its tags. */
export function cardTail(board: Board, card: Card): string | null {
  if (board.key !== "study") return null
  const lectures = card.fields.lectures
  const minutes = card.fields.minutes
  const parts = []
  if (typeof lectures === "number") parts.push(`${lectures} 讲`)
  if (typeof minutes === "number") parts.push(`${minutes} 分钟`)
  return parts.length ? `${card.fields.optional ? "可选 · " : ""}${parts.join(" · ")}` : null
}

/** Every word a search can find a card by. */
export function haystack(board: Board, card: Card): string {
  return [card.title, card.body ?? "", ...cardTags(board, card).map((tag) => tag.text), cardTail(board, card) ?? ""].join(" ")
}

/** The statuses a card walks along when it is swiped. */
export function mainlineOf(board: Board): Status[] {
  return board.statuses.filter((status) => !status.side)
}

/** The statuses a swipe leads to: the next one on a swipe left and the previous one on a swipe right. */
export function neighbors(board: Board, card: Card): { next: Status | null; previous: Status | null } {
  const line = mainlineOf(board)
  const index = line.findIndex((status) => status.name === card.status)
  if (index < 0) return { next: null, previous: null }
  return { next: line[index + 1] ?? null, previous: line[index - 1] ?? null }
}

/** Whether a card can be changed through the form, which needs a field that is not chosen by pills. */
export function hasForm(board: Board): boolean {
  return board.fields.some((field) => field.editable && field.kind !== "enum")
}

/** Whether a card has a field only the form can change, like a number or a flag. Links and notes are changed in place in the detail. */
export function needsForm(board: Board): boolean {
  return board.fields.some((field) => field.editable && (field.kind === "number" || field.kind === "flag"))
}

/** The day part of a timestamp in the local zone, like 12/10. */
export function dayLabel(iso: string | null | undefined): string | null {
  if (!iso) return null
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return null
  return `${String(date.getMonth() + 1).padStart(2, "0")}/${String(date.getDate()).padStart(2, "0")}`
}

/** The time of day of a timestamp in the local zone, like 09:40. */
export function clockLabel(iso: string | null | undefined): string | null {
  if (!iso) return null
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return null
  return `${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}`
}

/** The gray line under a title in the detail. */
export function metaLine(board: Board, card: Card): string {
  const parts: string[] = []
  if (board.key === "input") {
    parts.push(hostOf(card.fields.url) ?? "")
    parts.push(`加入于 ${dayLabel(card.createdAt) ?? ""}`)
  } else if (board.key === "task") {
    const repo = board.fields.find((field) => field.key === "repo")
    const option = repo && optionOf(repo, card.fields.repo)
    parts.push(option?.label ?? "")
    parts.push(`创建于 ${dayLabel(card.createdAt) ?? ""}`)
  } else if (board.key === "output") {
    parts.push(`创建于 ${dayLabel(card.createdAt) ?? ""}`)
  } else {
    const lectures = card.fields.lectures
    const minutes = card.fields.minutes
    if (typeof lectures === "number") parts.push(`${lectures} 讲`)
    if (typeof minutes === "number") parts.push(`${minutes} 分钟`)
    if (card.fields.optional) parts.push("可选章节")
  }
  return parts.filter(Boolean).join(" · ")
}
