/**
 * Shared ledger state for the whole panel.
 *
 * The server is the source of truth. Ranges of transactions are fetched on
 * demand by the views that show them, and every change signal from the
 * WebSocket refetches the ranges currently on screen. A signal that carries
 * an Agent change is kept as the latest one, which the ledger tab uses to
 * bring the entry the Agent touched into view.
 */

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react"
import { api, type CategoryInput, type EntryInput, SOCKET_URL } from "@/lib/api"
import { toIso } from "@/lib/time"
import type { AgentChange, Bootstrap, Category, Transaction } from "@/lib/types"

type ChangeSignal = { type: string; reason?: string; change?: AgentChange }

const EMPTY_CATEGORIES: Category[] = []

export function rangeKey(from: Date, to: Date): string {
  return `${toIso(from)}|${toIso(to)}`
}

interface LedgerValue {
  ready: boolean
  connected: boolean
  /** True while the panel shows demo data, which lives apart from the real ledger. */
  demo: boolean
  version: string
  categories: Category[]
  categoryMap: Record<string, Category>
  ranges: Record<string, Transaction[]>
  /** The entry the Agent's latest write touched, or null before the first one. */
  agentChange: AgentChange | null
  watchRange: (key: string) => void
  unwatchRange: (key: string) => void
  createTransaction: (input: EntryInput) => Promise<Transaction>
  updateTransaction: (id: string, input: Partial<EntryInput>) => Promise<Transaction>
  deleteTransaction: (id: string) => Promise<void>
  createCategory: (input: CategoryInput) => Promise<Category>
  updateCategory: (id: string, input: Partial<CategoryInput> & { isEnabled?: boolean }) => Promise<Category>
}

const LedgerContext = createContext<LedgerValue | null>(null)

export function LedgerProvider({ children }: { children: ReactNode }) {
  const [bootstrap, setBootstrap] = useState<Bootstrap | null>(null)
  const [connected, setConnected] = useState(false)
  const [ranges, setRanges] = useState<Record<string, Transaction[]>>({})
  const [agentChange, setAgentChange] = useState<AgentChange | null>(null)
  const watched = useRef(new Set<string>())
  const versions = useRef(new Map<string, number>())
  const refreshTimer = useRef<number | undefined>(undefined)
  const handler = useRef<(signal: ChangeSignal) => void>(() => {})

  const reloadBootstrap = useCallback(async () => {
    try {
      setBootstrap(await api.bootstrap())
    } catch (error) {
      console.error("bootstrap failed", error)
    }
  }, [])

  const loadRange = useCallback(async (key: string) => {
    // Only the newest request per range may write, so a slow older answer
    // can never overwrite a fresher one.
    const version = (versions.current.get(key) ?? 0) + 1
    versions.current.set(key, version)
    const [from, to] = key.split("|")
    try {
      const page = await api.transactions(from, to)
      if (versions.current.get(key) !== version) return
      setRanges((previous) => ({ ...previous, [key]: page.transactions }))
    } catch (error) {
      console.error("load range failed", error)
    }
  }, [])

  const refresh = useCallback(
    (reason: string) => {
      // Categories and a switch of ledger change what the bootstrap describes.
      if (reason === "categories" || reason === "dataset") void reloadBootstrap()
      for (const key of watched.current) void loadRange(key)
    },
    [loadRange, reloadBootstrap],
  )

  handler.current = (signal) => {
    if (signal.reason === "agent" && signal.change) setAgentChange(signal.change)
    window.clearTimeout(refreshTimer.current)
    refreshTimer.current = window.setTimeout(() => refresh(signal.reason ?? "transactions"), 40)
  }

  useEffect(() => {
    let closed = false
    let socket: WebSocket | null = null
    let retry: number | undefined

    const connect = () => {
      socket = new WebSocket(SOCKET_URL)
      socket.onopen = () => setConnected(true)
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

    void reloadBootstrap()
    connect()
    return () => {
      closed = true
      window.clearTimeout(retry)
      window.clearTimeout(refreshTimer.current)
      socket?.close()
    }
  }, [reloadBootstrap])

  const watchRange = useCallback(
    (key: string) => {
      watched.current.add(key)
      void loadRange(key)
    },
    [loadRange],
  )

  const unwatchRange = useCallback((key: string) => {
    watched.current.delete(key)
  }, [])

  const createTransaction = useCallback(async (input: EntryInput) => {
    const item = await api.createTransaction(input)
    refresh("transactions")
    return item
  }, [refresh])

  const updateTransaction = useCallback(
    async (id: string, input: Partial<EntryInput>) => {
      const item = await api.updateTransaction(id, input)
      refresh("transactions")
      return item
    },
    [refresh],
  )

  const deleteTransaction = useCallback(
    async (id: string) => {
      await api.deleteTransaction(id)
      refresh("transactions")
    },
    [refresh],
  )

  const createCategory = useCallback(
    async (input: CategoryInput) => {
      const category = await api.createCategory(input)
      refresh("categories")
      return category
    },
    [refresh],
  )

  const updateCategory = useCallback(
    async (id: string, input: Partial<CategoryInput> & { isEnabled?: boolean }) => {
      const category = await api.updateCategory(id, input)
      refresh("categories")
      return category
    },
    [refresh],
  )

  const categories = bootstrap?.categories ?? EMPTY_CATEGORIES
  const categoryMap = useMemo(
    () => Object.fromEntries(categories.map((category) => [category.id, category])),
    [categories],
  )

  const value: LedgerValue = {
    ready: bootstrap !== null,
    connected,
    demo: bootstrap?.demo ?? false,
    version: bootstrap?.version ?? "",
    categories,
    categoryMap,
    ranges,
    agentChange,
    watchRange,
    unwatchRange,
    createTransaction,
    updateTransaction,
    deleteTransaction,
    createCategory,
    updateCategory,
  }

  return <LedgerContext.Provider value={value}>{children}</LedgerContext.Provider>
}

export function useLedger(): LedgerValue {
  const value = useContext(LedgerContext)
  if (!value) throw new Error("useLedger must be used inside LedgerProvider")
  return value
}

/** Transactions with occurredAt in [from, to), or undefined while loading. */
export function useTransactions(from: Date, to: Date): Transaction[] | undefined {
  const ledger = useLedger()
  const key = rangeKey(from, to)
  useEffect(() => {
    ledger.watchRange(key)
    return () => ledger.unwatchRange(key)
  }, [ledger.watchRange, ledger.unwatchRange, key])
  return ledger.ranges[key]
}
