/** What a board shows, kept from one opening to the next. */

import { useCallback, useState } from "react"
import type { BoardKey } from "./types"

export interface BoardUi {
  /** The column on show. Null is the empty status of a board that has one, undefined means none was chosen yet. */
  status: string | null | undefined
  /** Per filterable field: the value it is narrowed to, or null for all. */
  filters: Record<string, string | null>
  search: string
}

type UiMap = Partial<Record<BoardKey, BoardUi>>

const KEY = "boards.ui.v1"
const TAB_KEY = "boards.tab"

const EMPTY: BoardUi = { status: undefined, filters: {}, search: "" }

function read(): UiMap {
  try {
    const parsed = JSON.parse(localStorage.getItem(KEY) ?? "{}") as UiMap
    return parsed && typeof parsed === "object" ? parsed : {}
  } catch {
    return {}
  }
}

function write(map: UiMap): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(map))
  } catch {
    // A storage that cannot be written only costs remembering, never the current session.
  }
}

/** The column, the filters and the search of one board, saved as soon as they change. */
export function useBoardUi(board: BoardKey): [BoardUi, (patch: Partial<BoardUi>) => void] {
  const [ui, setUi] = useState<BoardUi>(() => ({ ...EMPTY, ...read()[board] }))
  const update = useCallback(
    (patch: Partial<BoardUi>) =>
      setUi((previous) => {
        const next = { ...previous, ...patch }
        write({ ...read(), [board]: next })
        return next
      }),
    [board],
  )
  return [ui, update]
}

export function readTab(): string | null {
  try {
    return localStorage.getItem(TAB_KEY)
  } catch {
    return null
  }
}

export function writeTab(tab: string): void {
  try {
    localStorage.setItem(TAB_KEY, tab)
  } catch {
    // A storage that cannot be written only costs remembering.
  }
}

