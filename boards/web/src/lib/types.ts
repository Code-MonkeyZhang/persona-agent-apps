/** Payload shapes of the panel API. Every board describes itself, so the panel draws what it is told. */

export type BoardKey = "task" | "study" | "input" | "output"

export type Platform = "desktop" | "mobile"

export interface Option {
  value: string
  label: string
  /** The strong color of a bar or a count. */
  color: string
  /** The soft background of a tag. */
  tint: string
  /** The text color of a tag on its tint. */
  ink: string
}

export interface Status {
  /** Null is the empty status, which is shown under its label. */
  name: string | null
  label: string
  color: string
  /** A side status is not on the swipe line. */
  side: boolean
}

export type FieldKind = "enum" | "text" | "path" | "url" | "number" | "flag"

export interface Field {
  key: string
  label: string
  kind: FieldKind
  required: boolean
  filterable: boolean
  /** Has a row of pills in the detail. */
  pill: boolean
  editable: boolean
  /** What an unset value is called. */
  noneLabel: string
  options: Option[]
}

export interface Board {
  key: BoardKey
  name: string
  prefix: string | null
  idKind: "number" | "section" | "issue"
  statuses: Status[]
  /** The status whose entry stamps the time of completion. */
  terminal: string | null
  /** The enum field that colors the left bar of a card. */
  colorField: string | null
  fields: Field[]
  canAdd: boolean
  canDelete: boolean
  /** The source of truth is elsewhere and the board only mirrors it. */
  external: boolean
}

export interface Card {
  board: BoardKey
  id: string
  /** The code a card is known by, which carries the prefix of its board. */
  code: string
  title: string
  body: string | null
  status: string | null
  fields: Record<string, unknown>
  source: "manual" | "agent" | "imported" | "synced"
  createdAt: string
  updatedAt: string
  doneAt: string | null
}

/** How the mirror of the GitHub Project stands. */
export interface TaskState {
  configured: boolean
  syncedAt: string | null
  /** The last sync failed and the mirror shows data from an earlier moment. */
  stale: boolean
  owner: string
  project: number
}

export interface Bootstrap {
  version: string
  now: string
  boards: Board[]
  task: TaskState
}

export interface MoveResult {
  moved: Card[]
  skipped: string[]
  failed: string[]
}

export interface Note {
  name: string
  path: string
  content: string
  truncated: boolean
}

/** What a create or a patch sends. The keys name the fields of the board. */
export type CardInput = Record<string, unknown>
