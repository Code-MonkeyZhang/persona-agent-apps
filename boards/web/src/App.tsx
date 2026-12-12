/**
 * The shell shared by both entries: four boards that load on first use and
 * then stay mounted, under one state provider. Both a phone and a desktop
 * panel switch boards with the tab bar at the bottom.
 */

import { useEffect, useState } from "react"
import { GraduationCap, Inbox, Kanban, Send, WifiOff, type LucideIcon } from "lucide-react"
import { Banner } from "@/components/parts"
import type { BoardKey, Platform } from "@/lib/types"
import { readTab, writeTab } from "@/lib/uiState"
import { cn } from "@/lib/utils"
import { BoardsProvider, useBoards, type UndoState } from "@/store/BoardsProvider"
import { BoardView } from "@/views/BoardView"

const TABS: readonly { key: BoardKey; label: string; icon: LucideIcon }[] = [
  { key: "task", label: "任务", icon: Kanban },
  { key: "study", label: "学习", icon: GraduationCap },
  { key: "input", label: "内容输入", icon: Inbox },
  { key: "output", label: "内容输出", icon: Send },
]

/** How long the undo bar of a move stays on screen. */
const UNDO_MS = 4000

export function App({ platform }: { platform: Platform }) {
  return (
    <BoardsProvider>
      <Shell platform={platform} />
    </BoardsProvider>
  )
}

function Shell({ platform }: { platform: Platform }) {
  const { ready, connected, notice, dismissNotice, undo, undoLast } = useBoards()
  const [tab, setTab] = useState<BoardKey>(() => (TABS.some((entry) => entry.key === readTab()) ? (readTab() as BoardKey) : "task"))
  // A board mounts the first time it is selected and then stays mounted, so its state survives switching.
  const [mounted, setMounted] = useState<Partial<Record<BoardKey, boolean>>>({ [tab]: true })

  const select = (next: BoardKey) => {
    setTab(next)
    writeTab(next)
    setMounted((previous) => (previous[next] ? previous : { ...previous, [next]: true }))
  }

  if (!ready) return <div className="h-dvh bg-page" />

  return (
    <div data-platform={platform} className="relative flex h-dvh flex-col bg-page pt-[env(safe-area-inset-top)]">
      {!connected && (
        <div className="px-4 pt-2">
          <Banner icon={<WifiOff size={14} className="shrink-0" aria-hidden />}>连接断开，正在重试…</Banner>
        </div>
      )}
      {notice && (
        <div className="px-4 pt-2">
          <Banner tone="danger" actions={[{ label: "知道了", run: dismissNotice }]}>
            {notice.text}
          </Banner>
        </div>
      )}
      <main className="relative min-h-0 flex-1">
        {TABS.map(({ key }) => (
          <section
            key={key}
            role="tabpanel"
            aria-hidden={tab !== key}
            className={cn("absolute inset-0 outline-none", tab !== key && "invisible")}
          >
            {mounted[key] && <BoardView boardKey={key} active={tab === key} platform={platform} />}
          </section>
        ))}
      </main>
      <UndoBar undo={undo} onUndo={undoLast} />
      <nav aria-label="标签栏" className="material z-30 shrink-0 border-t border-hairline">
          <div className="grid grid-cols-4 pb-[env(safe-area-inset-bottom)]">
            {TABS.map(({ key, label, icon: Icon }) => (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={tab === key}
                onClick={() => select(key)}
                className={cn(
                  "flex h-[49px] flex-col items-center justify-center gap-0.5 text-[10px] transition-colors",
                  tab === key ? "font-semibold text-brand" : "text-label-secondary",
                )}
              >
                <Icon size={26} strokeWidth={1.8} aria-hidden />
                {label}
              </button>
            ))}
          </div>
      </nav>
    </div>
  )
}

/** The bar that offers to put the last moved card back for a few seconds. */
function UndoBar({ undo, onUndo }: { undo: UndoState | null; onUndo: () => void }) {
  const [shown, setShown] = useState<UndoState | null>(null)
  const { boards } = useBoards()

  useEffect(() => {
    setShown(undo)
    if (!undo) return
    const timer = window.setTimeout(() => setShown(null), UNDO_MS)
    return () => window.clearTimeout(timer)
  }, [undo])

  if (!shown) return null
  const label = boards[shown.board]?.statuses.find((status) => status.name === shown.to)?.label ?? ""
  return (
    <div
      className="pointer-events-none absolute inset-x-0 z-40 flex justify-center px-4 bottom-[calc(env(safe-area-inset-bottom)+61px)]"
    >
      <div
        role="status"
        className="pointer-events-auto flex h-11 animate-rise-in items-center gap-3 rounded-full bg-label py-1 pr-2 pl-4 text-[13px] font-semibold text-white shadow-[0_8px_24px_rgba(0,0,0,0.24)]"
      >
        <span>已移到{label}</span>
        <button type="button" onClick={onUndo} className="rounded-full bg-white/20 px-3 py-1.5 text-white transition-colors hover:bg-white/30">
          撤销
        </button>
      </div>
    </div>
  )
}
