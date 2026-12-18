/**
 * Shared board state for the whole panel.
 *
 * The server is the source of truth. A board is fetched the first time it is
 * shown and read again on every change signal from the WebSocket. An edit is
 * applied to what is on screen at once and sent right after. When the server
 * refuses it or cannot be reached, the card falls back to what the server
 * holds and a notice says why.
 *
 * The overlay of edits in flight sits on top of the fetched cards, so a
 * change signal that arrives meanwhile can never put an old card back.
 */

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react"
import { ApiError, api, SOCKET_URL } from "@/lib/api"
import type { Board, BoardKey, Bootstrap, Card, CardInput, MoveResult, TaskState } from "@/lib/types"

type ChangeSignal = { type: string; reason?: string; board?: string; ids?: string[] }

export interface Notice {
  tone: "danger" | "warning"
  text: string
}

export interface UndoState {
  board: BoardKey
  id: string
  /** The status the card came from, which is where undo puts it back. */
  from: string | null
  /** The status the card was moved to. */
  to: string | null
}

interface BoardsValue {
  ready: boolean
  connected: boolean
  order: BoardKey[]
  boards: Record<BoardKey, Board>
  task: TaskState
  syncing: boolean
  notice: Notice | null
  undo: UndoState | null
  /** The cards of every board with every edit in flight applied. */
  views: Record<BoardKey, Card[]>
  /** Marks a board as on screen, which is what makes it fetched and refreshed. */
  visit: (board: BoardKey) => void
  syncTasks: (force?: boolean) => Promise<void>
  create: (board: BoardKey, input: CardInput) => Promise<Card>
  patch: (board: BoardKey, id: string, input: CardInput) => Promise<Card>
  /** Reads the title of the page a card points at and returns the card as the server holds it afterwards. */
  fetchTitle: (board: BoardKey, id: string) => Promise<Card>
  move: (board: BoardKey, ids: string[], status: string | null) => Promise<MoveResult>
  remove: (board: BoardKey, id: string) => Promise<void>
  saveToken: (token: string) => Promise<void>
  clearToken: () => Promise<void>
  undoLast: () => void
  dismissNotice: () => void
}

const ORDER: BoardKey[] = ["task", "study", "input", "output"]
const EMPTY: Card[] = []
// A mirror older than this is synced again when the task board is on screen.
const SYNC_AFTER_MS = 5 * 60 * 1000
// After a failed sync the panel waits this long before trying again on its own.
const RETRY_AFTER_MS = 60 * 1000
const NOTICE_MS = 6000

const BoardsContext = createContext<BoardsValue | null>(null)

const keyOf = (board: BoardKey, id: string) => `${board}/${id}`

const messageOf = (caught: unknown) => (caught instanceof ApiError ? caught.message : String(caught))

const sameTask = (a: TaskState, b: TaskState) =>
  a.configured === b.configured && a.syncedAt === b.syncedAt && a.stale === b.stale

function omit<T>(map: Record<string, T>, keys: string[]): Record<string, T> {
  const next = { ...map }
  for (const key of keys) delete next[key]
  return next
}

/** A card with an edit applied, the way it will look once the server has it. */
function withInput(card: Card, input: CardInput): Card {
  const next: Card = { ...card, fields: { ...card.fields } }
  for (const [key, value] of Object.entries(input)) {
    if (key === "status" || key === "title" || key === "body") {
      ;(next as unknown as Record<string, unknown>)[key] = value
    } else {
      next.fields[key] = value
    }
  }
  return next
}

export function BoardsProvider({ children }: { children: ReactNode }) {
  const [bootstrap, setBootstrap] = useState<Bootstrap | null>(null)
  const [connected, setConnected] = useState(false)
  const [cards, setCards] = useState<Partial<Record<BoardKey, Card[]>>>({})
  const [overrides, setOverrides] = useState<Record<string, Card>>({})
  const [hidden, setHidden] = useState<Record<string, boolean>>({})
  const [visited, setVisited] = useState<Partial<Record<BoardKey, boolean>>>({})
  const [syncing, setSyncing] = useState(false)
  const [notice, setNotice] = useState<Notice | null>(null)
  const [undo, setUndo] = useState<UndoState | null>(null)

  const loaded = useRef(new Set<BoardKey>())
  const versions = useRef(new Map<BoardKey, number>())
  const deleting = useRef(new Set<string>())
  const syncingNow = useRef(false)
  const lastSyncAttempt = useRef(0)
  const noticeTimer = useRef<number | undefined>(undefined)
  const handler = useRef<(signal: ChangeSignal) => void>(() => {})
  // What the callbacks need of the latest state without being re-created for it.
  const latest = useRef({ cards, overrides })
  latest.current = { cards, overrides }

  const refresh = useCallback(async () => {
    try {
      setBootstrap(await api.bootstrap())
    } catch (error) {
      console.error("bootstrap failed", error)
    }
  }, [])

  const load = useCallback(async (board: BoardKey) => {
    loaded.current.add(board)
    // Only the newest request per board may write, so a slow older answer can never overwrite a fresher one.
    const version = (versions.current.get(board) ?? 0) + 1
    versions.current.set(board, version)
    try {
      const page = await api.cards(board)
      if (versions.current.get(board) !== version) return
      setCards((previous) => ({ ...previous, [board]: page.cards }))
      // A card whose deletion finished is not coming back, so its mark can go.
      setHidden((previous) => {
        const stale = Object.keys(previous).filter((key) => key.startsWith(`${board}/`) && !deleting.current.has(key))
        return stale.length ? omit(previous, stale) : previous
      })
      setBootstrap((previous) => (previous && !sameTask(previous.task, page.task) ? { ...previous, task: page.task } : previous))
    } catch (error) {
      console.error("load failed", error)
    }
  }, [])

  const merge = useCallback((board: BoardKey, saved: Card[]) => {
    setCards((previous) => {
      const list = previous[board]
      if (!list) return previous
      const byId = new Map(saved.map((card) => [card.id, card]))
      return { ...previous, [board]: list.map((card) => byId.get(card.id) ?? card) }
    })
  }, [])

  const fail = useCallback((caught: unknown) => {
    window.clearTimeout(noticeTimer.current)
    setNotice({ tone: "danger", text: `改动没有保存：${messageOf(caught)}` })
    noticeTimer.current = window.setTimeout(() => setNotice(null), NOTICE_MS)
  }, [])

  handler.current = (signal) => {
    if (signal.reason === "sync") void refresh()
    const board = signal.board as BoardKey | undefined
    // A board that is not on screen is read when it next comes on screen.
    if (board && loaded.current.has(board)) void load(board)
  }

  useEffect(() => {
    let closed = false
    let socket: WebSocket | null = null
    let retry: number | undefined
    let opened = false

    const connect = () => {
      socket = new WebSocket(SOCKET_URL)
      socket.onopen = () => {
        setConnected(true)
        if (opened) {
          // Nothing was signaled while the socket was down, so everything on screen is read again.
          void refresh()
          for (const board of loaded.current) void load(board)
        }
        opened = true
      }
      socket.onmessage = (event) => {
        try {
          const signal = JSON.parse(String(event.data)) as ChangeSignal
          if (signal.type === "change") handler.current(signal)
        } catch {
          // A malformed frame is ignored, the next one brings the next change.
        }
      }
      socket.onclose = () => {
        setConnected(false)
        if (!closed) retry = window.setTimeout(connect, 1500)
      }
      socket.onerror = () => socket?.close()
    }

    void refresh()
    connect()
    return () => {
      closed = true
      window.clearTimeout(retry)
      window.clearTimeout(noticeTimer.current)
      socket?.close()
    }
  }, [refresh, load])

  const syncTasks = useCallback(
    async (force = false) => {
      if (syncingNow.current) return
      syncingNow.current = true
      lastSyncAttempt.current = Date.now()
      setSyncing(true)
      try {
        await api.syncTasks(force)
      } catch (error) {
        // The stale mark in the refreshed state is what tells the board that the sync failed.
        console.error("sync failed", error)
      } finally {
        await refresh()
        if (loaded.current.has("task")) await load("task")
        syncingNow.current = false
        setSyncing(false)
      }
    },
    [refresh, load],
  )

  const task = bootstrap?.task
  const taskKey = task ? `${task.configured}|${task.syncedAt}|${task.stale}` : ""
  useEffect(() => {
    if (!connected || !task?.configured || !visited.task) return
    const age = task.syncedAt ? Date.now() - Date.parse(task.syncedAt) : Number.POSITIVE_INFINITY
    if (age < SYNC_AFTER_MS) return
    if (Date.now() - lastSyncAttempt.current < RETRY_AFTER_MS) return
    void syncTasks()
  }, [taskKey, visited.task, connected, syncTasks])

  const visit = useCallback((board: BoardKey) => {
    setVisited((previous) => (previous[board] ? previous : { ...previous, [board]: true }))
    void load(board)
  }, [load])

  const patch = useCallback(
    async (board: BoardKey, id: string, input: CardInput): Promise<Card> => {
      const key = keyOf(board, id)
      const current = latest.current.overrides[key] ?? latest.current.cards[board]?.find((card) => card.id === id)
      if (!current) throw new ApiError(404, "没有找到这张卡片")
      setOverrides((previous) => ({ ...previous, [key]: withInput(current, input) }))
      try {
        const saved = await api.patch(board, id, input)
        merge(board, [saved])
        setOverrides((previous) => omit(previous, [key]))
        return saved
      } catch (caught) {
        setOverrides((previous) => omit(previous, [key]))
        fail(caught)
        throw caught
      }
    },
    [merge, fail],
  )

  const fetchTitle = useCallback(
    async (board: BoardKey, id: string): Promise<Card> => {
      try {
        // The title is unknown until the server has read it, so there is nothing to show ahead of the answer.
        const saved = await api.fetchTitle(board, id)
        merge(board, [saved])
        return saved
      } catch (caught) {
        fail(caught)
        throw caught
      }
    },
    [merge, fail],
  )

  const move = useCallback(
    async (board: BoardKey, ids: string[], status: string | null): Promise<MoveResult> => {
      const affected = (latest.current.cards[board] ?? []).filter((card) => ids.includes(card.id))
      if (affected.length === 0) return { moved: [], skipped: [], failed: ["没有找到这张卡片"] }
      const keys = affected.map((card) => keyOf(board, card.id))
      setOverrides((previous) => ({
        ...previous,
        ...Object.fromEntries(affected.map((card) => [keyOf(board, card.id), { ...card, status }])),
      }))
      try {
        const result = await api.move(board, ids, status)
        merge(board, result.moved)
        setOverrides((previous) => omit(previous, keys))
        if (result.failed.length > 0) {
          window.clearTimeout(noticeTimer.current)
          setNotice({ tone: "danger", text: `有卡片没有移动：${result.failed.join("；")}` })
          noticeTimer.current = window.setTimeout(() => setNotice(null), NOTICE_MS)
        }
        // Only a single card leaves something worth putting back.
        if (result.moved.length === 1) {
          setUndo({ board, id: result.moved[0].id, from: affected[0].status, to: status })
        }
        return result
      } catch (caught) {
        setOverrides((previous) => omit(previous, keys))
        fail(caught)
        return { moved: [], skipped: [], failed: [messageOf(caught)] }
      }
    },
    [merge, fail],
  )

  const create = useCallback(
    async (board: BoardKey, input: CardInput) => {
      const card = await api.create(board, input)
      void load(board)
      return card
    },
    [load],
  )

  const remove = useCallback(
    async (board: BoardKey, id: string) => {
      const key = keyOf(board, id)
      deleting.current.add(key)
      setHidden((previous) => ({ ...previous, [key]: true }))
      setUndo(null)
      try {
        await api.remove(board, id)
      } catch (caught) {
        setHidden((previous) => omit(previous, [key]))
        fail(caught)
        throw caught
      } finally {
        deleting.current.delete(key)
      }
    },
    [fail],
  )

  const saveToken = useCallback(
    async (token: string) => {
      await api.saveToken(token)
      await refresh()
      if (loaded.current.has("task")) await load("task")
    },
    [refresh, load],
  )

  const clearToken = useCallback(async () => {
    await api.clearToken()
    await refresh()
  }, [refresh])

  const undoLast = useCallback(() => {
    if (!undo) return
    const target = undo
    setUndo(null)
    void move(target.board, [target.id], target.from)
  }, [undo, move])

  const dismissNotice = useCallback(() => {
    window.clearTimeout(noticeTimer.current)
    setNotice(null)
  }, [])

  const boards = useMemo(() => {
    const map = {} as Record<BoardKey, Board>
    for (const board of bootstrap?.boards ?? []) map[board.key] = board
    return map
  }, [bootstrap])

  const views = useMemo(() => {
    const view = {} as Record<BoardKey, Card[]>
    for (const board of ORDER) {
      const list = cards[board] ?? EMPTY
      const touched = Object.keys(overrides).some((key) => key.startsWith(`${board}/`)) || Object.keys(hidden).some((key) => key.startsWith(`${board}/`))
      view[board] = touched
        ? list.filter((card) => !hidden[keyOf(board, card.id)]).map((card) => overrides[keyOf(board, card.id)] ?? card)
        : list
    }
    return view
  }, [cards, overrides, hidden])

  const value: BoardsValue = {
    ready: bootstrap !== null,
    connected,
    order: ORDER,
    boards,
    task: task ?? { configured: false, syncedAt: null, stale: false, owner: "", project: 0 },
    syncing,
    notice,
    undo,
    views,
    visit,
    syncTasks,
    create,
    patch,
    fetchTitle,
    move,
    remove,
    saveToken,
    clearToken,
    undoLast,
    dismissNotice,
  }

  return <BoardsContext.Provider value={value}>{children}</BoardsContext.Provider>
}

export function useBoards(): BoardsValue {
  const value = useContext(BoardsContext)
  if (!value) throw new Error("useBoards must be used inside BoardsProvider")
  return value
}
