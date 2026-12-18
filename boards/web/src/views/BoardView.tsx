/**
 * One board. A phone shows the status strip and the one column it picks. A
 * desktop panel shows every status as a column beside the others, with room
 * to scroll sideways when they do not all fit, and a mouse carries a card
 * from one column to another. The detail of the selected card opens over
 * whichever is on show.
 */

import { useEffect, useMemo, useRef, useState, type DragEvent, type ReactNode } from "react"
import { GitBranch, Inbox, RefreshCw, Search, SearchX, Unplug, X } from "lucide-react"
import { CardDetail } from "@/components/CardDetail"
import { CardForm } from "@/components/CardForm"
import { FilterRow } from "@/components/FilterRow"
import { FilterSheet } from "@/components/FilterSheet"
import { NoteSheet, type NoteTarget } from "@/components/NoteSheet"
import { SwipeCard } from "@/components/SwipeCard"
import { TokenSheet } from "@/components/TokenSheet"
import { Banner, EmptyState } from "@/components/parts"
import { IosAlert, Sheet } from "@/components/Sheet"
import { StatusBar } from "@/components/StatusBar"
import { ApiError, api } from "@/lib/api"
import { useFrame } from "@/lib/layout"
import { clockLabel, filterValue, haystack, openStatus, UNSET } from "@/lib/present"
import type { Board, BoardKey, Card, Platform, Status } from "@/lib/types"
import { useBoardUi } from "@/lib/uiState"
import { cn } from "@/lib/utils"
import { useBoards } from "@/store/BoardsProvider"

/** Whether a card passes every filter that is set. */
function passes(board: Board, card: Card, filters: Record<string, string | null>): boolean {
  return board.fields
    .filter((field) => field.filterable)
    .every((field) => {
      const wanted = filters[field.key]
      if (wanted == null) return true
      const raw = card.fields[field.key]
      const set = raw !== null && raw !== undefined && raw !== ""
      return wanted === UNSET ? !set : set && filterValue(field, raw) === wanted
    })
}

/** Whether a drag in progress carries a card. */
const carriesCard = (event: DragEvent) => event.dataTransfer.types.includes("text/plain")

/**
 * One status of a desktop board: its heading with a count, its cards, and
 * the target a dragged card is dropped on.
 */
function Column({
  status,
  count,
  live,
  droppable,
  onDrop,
  children,
}: {
  status: Status
  /** How many cards the column holds under the filters on show. */
  count: number
  /** A mouse is carrying a card right now. A column only lights up while one is. */
  live: boolean
  droppable: boolean
  onDrop: (cardId: string, status: string | null) => void
  children: ReactNode
}) {
  const [over, setOver] = useState(false)
  // Drag events fire for every child the pointer crosses, so entering and leaving are counted and the column dims only once the last one is left.
  const depth = useRef(0)

  // A drag that is given up sends no event to the column it was over, so the highlight ends with the drag.
  useEffect(() => {
    if (live) return
    depth.current = 0
    setOver(false)
  }, [live])

  return (
    <section
      aria-label={status.label}
      onDragEnter={(event) => {
        if (!droppable || !carriesCard(event)) return
        depth.current += 1
        setOver(true)
      }}
      onDragOver={(event) => {
        if (!droppable || !carriesCard(event)) return
        event.preventDefault()
        event.dataTransfer.dropEffect = "move"
      }}
      onDragLeave={() => {
        if (depth.current === 0) return
        depth.current -= 1
        if (depth.current === 0) window.setTimeout(() => depth.current === 0 && setOver(false), 0)
      }}
      onDrop={(event) => {
        if (!droppable || !carriesCard(event)) return
        event.preventDefault()
        depth.current = 0
        setOver(false)
        const cardId = event.dataTransfer.getData("text/plain")
        if (cardId) onDrop(cardId, status.name)
      }}
      className={cn(
        "flex min-h-0 min-w-[220px] max-w-[400px] flex-1 basis-0 flex-col rounded-[12px] border pb-2",
        over && live ? "border-brand bg-brand-soft" : "border-line bg-card",
      )}
    >
      <header className="flex items-center gap-1.5 px-3 pt-2.5 pb-1">
        <span aria-hidden className="size-2 shrink-0 rounded-full" style={{ background: status.color }} />
        <h3 className={cn("min-w-0 flex-1 truncate text-[12.5px] font-bold", status.side ? "text-label-secondary" : "text-[#3a3a3e]")}>
          {status.label}
        </h3>
        <span className="tabular text-[11px] font-semibold" style={{ color: count ? (status.side ? "#a1a1aa" : status.color) : "#aeaeb2" }}>
          {count}
        </span>
      </header>
      <div data-scroll className="no-scrollbar flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto overscroll-contain px-2 pt-1">
        {count === 0 ? <p className="py-5 text-center text-[11px] text-label-tertiary">空列</p> : children}
      </div>
    </section>
  )
}

/**
 * Every column of a desktop board side by side. A sideways wheel or a mouse
 * held down on a gap, a heading or the empty part of a column takes them
 * sideways when they do not all fit.
 */
function Lanes({ children }: { children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null)
  const pan = useRef<{ pointerId: number; x: number; left: number } | null>(null)

  // Only the sideways part of a wheel moves the columns, because a column stops the native scroll chain. A vertical wheel never turns sideways, and a column that still has room keeps answering it itself.
  useEffect(() => {
    const lanes = ref.current
    if (!lanes) return
    const onWheel = (event: WheelEvent) => {
      if (event.ctrlKey || !event.deltaX) return
      const body = event.target instanceof Element ? event.target.closest<HTMLElement>("[data-scroll]") : null
      const room = body && event.deltaY && (event.deltaY < 0 ? body.scrollTop > 1 : body.scrollTop + body.clientHeight < body.scrollHeight - 1)
      if (!room) event.preventDefault()
      lanes.scrollLeft += event.deltaX
    }
    // React registers its wheel listeners as passive, so the default scroll is blocked from here.
    lanes.addEventListener("wheel", onWheel, { passive: false })
    return () => lanes.removeEventListener("wheel", onWheel)
  }, [])

  return (
    <div
      ref={ref}
      className="no-scrollbar flex min-h-0 flex-1 cursor-grab select-none gap-3 overflow-x-auto overscroll-contain px-4 pt-2 pb-4 active:cursor-grabbing"
      onPointerDown={(event) => {
        // A card under the pointer keeps the press for dragging the card or for opening its detail.
        const control = event.target instanceof Element && event.target.closest("[role='button'], a, button")
        if (control || event.button !== 0 || event.pointerType !== "mouse") return
        // The pressed part is cancelled as well, so a card that slides under the held mouse cannot pick up the drag.
        event.preventDefault()
        pan.current = { pointerId: event.pointerId, x: event.clientX, left: event.currentTarget.scrollLeft }
        event.currentTarget.setPointerCapture(event.pointerId)
      }}
      onPointerMove={(event) => {
        const start = pan.current
        if (!start || start.pointerId !== event.pointerId) return
        // A mouse that lets go outside the window sends no pointer up, so a move without the button ends the pan.
        if (!(event.buttons & 1)) {
          pan.current = null
          return
        }
        event.currentTarget.scrollLeft = start.left - (event.clientX - start.x)
      }}
      onPointerUp={() => {
        pan.current = null
      }}
      onPointerCancel={() => {
        pan.current = null
      }}
    >
      {children}
    </div>
  )
}

export function BoardView({ boardKey, active, platform }: { boardKey: BoardKey; active: boolean; platform: Platform }) {
  const store = useBoards()
  const { boards, views, visit, task, syncing, connected } = store
  const board = boards[boardKey]
  const frame = useFrame(platform)
  const cards = views[boardKey]
  const [ui, setUi] = useBoardUi(boardKey)
  const listRef = useRef<HTMLDivElement>(null)
  // True from the moment a mouse picks a card up until it lets go of it.
  const [dragLive, setDragLive] = useState(false)

  const [filterOpen, setFilterOpen] = useState(false)
  const [searching, setSearching] = useState(false)
  const [openId, setOpenId] = useState<string | null>(null)
  const [form, setForm] = useState<{ open: boolean; card: Card | null }>({ open: false, card: null })
  const [note, setNote] = useState<NoteTarget | null>(null)
  const [tokenOpen, setTokenOpen] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState<Card | null>(null)
  const [alert, setAlert] = useState<string | null>(null)

  useEffect(() => {
    visit(boardKey)
  }, [visit, boardKey])

  // A board is only drawn once the server has described it, and every hook runs before that check.
  const filterable = board ? board.fields.filter((field) => field.filterable) : []
  const clearAll = Object.fromEntries(filterable.map((field) => [field.key, null]))
  // The column stays as it was left as long as the board still has it, otherwise the board opens on its usual one.
  const chosen = ui.status !== undefined && board?.statuses.some((status) => status.name === ui.status) ? ui.status : undefined
  const statusName = board ? (chosen !== undefined ? chosen : openStatus(board)) : null
  const status = board?.statuses.find((candidate) => candidate.name === statusName) ?? null
  const keyword = ui.search.trim().toLocaleLowerCase()

  const matching = useMemo(
    () =>
      board
        ? cards.filter(
            (card) =>
              passes(board, card, ui.filters) &&
              (!keyword || haystack(board, card).toLocaleLowerCase().includes(keyword)),
          )
        : [],
    [cards, board, ui.filters, keyword],
  )
  const shown = useMemo(() => matching.filter((card) => (card.status ?? null) === statusName), [matching, statusName])
  const columns = useMemo(
    () => (board ? board.statuses.map((own) => ({ status: own, cards: matching.filter((card) => (card.status ?? null) === own.name) })) : []),
    [matching, board],
  )
  const counts = useMemo(() => {
    const result: Record<string, number> = {}
    for (const own of board?.statuses ?? []) result[own.label] = 0
    for (const card of cards) {
      const own = board?.statuses.find((candidate) => candidate.name === card.status)
      if (own) result[own.label] += 1
    }
    return result
  }, [cards, board])

  const openCard = openId ? (cards.find((card) => card.id === openId) ?? null) : null
  useEffect(() => {
    if (openId && !openCard) setOpenId(null)
  }, [openId, openCard])

  if (!board) return null

  const taskLocked = boardKey === "task" && (task.stale || !task.configured)
  const readOnly = !connected || taskLocked

  const selectStatus = (name: string | null) => {
    setUi({ status: name })
    listRef.current?.scrollTo({ top: 0 })
  }
  const clearFilters = () => {
    setUi({ filters: clearAll, search: "" })
    setSearching(false)
  }
  const showStatus = (card: Card) => setOpenId(card.id)
  const openNote = (card: Card) => setNote({ board: boardKey, id: card.id, title: card.title })
  const askDelete = (card: Card) => setConfirmDelete(card)
  const deleteCard = async () => {
    const card = confirmDelete
    setConfirmDelete(null)
    if (!card) return
    if (openId === card.id) setOpenId(null)
    try {
      await store.remove(boardKey, card.id)
    } catch {
      // The notice of the store already says what went wrong.
    }
  }
  const openFolder = async (card: Card, kind: "transcripts" | "code") => {
    try {
      await api.openFolder(boardKey, card.id, kind)
    } catch (caught) {
      setAlert(caught instanceof ApiError ? caught.message : String(caught))
    }
  }
  const moveTo = (card: Card, next: string | null) => void store.move(boardKey, [card.id], next)

  const cardNode = (card: Card) => (
    <SwipeCard
      key={card.id}
      board={board}
      card={card}
      platform={platform}
      readOnly={readOnly}
      selected={openId === card.id}
      compact={frame.compact}
      onSelect={showStatus}
      onMove={moveTo}
      onEdit={(target) => setForm({ open: true, card: target })}
      onDelete={askDelete}
      onDragStarted={() => setDragLive(true)}
      onDragStopped={() => setDragLive(false)}
    />
  )

  // The first column besides the one on show that holds a card, for the empty state to point at.
  const elsewhere = board.statuses.find((candidate) => counts[candidate.label] > 0 && candidate.name !== statusName)

  let banner: ReactNode = null
  if (boardKey === "task" && task.configured && task.stale && task.syncedAt) {
    banner = (
      <div className="px-4 pt-2">
        <Banner
          icon={<Unplug size={14} className="shrink-0" aria-hidden />}
          actions={[
            { label: "重试", run: () => void store.syncTasks(true) },
            { label: "更换 Token", run: () => setTokenOpen(true) },
          ]}
        >
          离线，显示 {clockLabel(task.syncedAt)} 同步的数据
        </Banner>
      </div>
    )
  }

  let body: ReactNode
  let lanes: ReactNode = null
  if (boardKey === "task" && !task.configured) {
    body = (
      <EmptyState
        icon={GitBranch}
        title="还没有连接 GitHub Project"
        message="录入一个 Token，任务看板就会镜像 Project 里的 open issue。"
        action="连接 GitHub"
        onAction={() => setTokenOpen(true)}
      />
    )
  } else if (boardKey === "task" && task.stale && !task.syncedAt) {
    body = (
      <EmptyState
        icon={Unplug}
        title="同步失败"
        message="连不上 GitHub，或者 Token 已经失效。"
        action={syncing ? undefined : "重试"}
        onAction={() => void store.syncTasks(true)}
      />
    )
  } else if (cards.length === 0) {
    body = boardKey === "task" && syncing ? (
      <EmptyState icon={RefreshCw} title="正在同步…" message="第一次同步要把 GitHub 上的条目全部拉下来。" />
    ) : (
      <EmptyState
        icon={Inbox}
        title={`${board.name}里还没有卡片`}
        message={board.canAdd ? "点右边的加号新增第一张，或者对 Agent 说一句让它加。" : "在 GitHub 上建的 issue 会自动出现在这里。"}
        action={board.canAdd ? "新增一张" : undefined}
        onAction={() => setForm({ open: true, card: null })}
      />
    )
  } else if (matching.length === 0) {
    body = <EmptyState icon={SearchX} title="没有匹配的卡片" message="换个筛选，或者清除搜索再试试。" action="清除筛选" onAction={clearFilters} />
  } else if (frame.kanban) {
    lanes = (
      <Lanes>
        {columns.map(({ status: own, cards: ownCards }) => (
          <Column
            key={own.label}
            status={own}
            count={ownCards.length}
            live={dragLive}
            droppable={!readOnly}
            onDrop={(cardId, next) => void store.move(boardKey, [cardId], next)}
          >
            {ownCards.map(cardNode)}
          </Column>
        ))}
      </Lanes>
    )
  } else if (shown.length === 0) {
    body = (
      <EmptyState
        icon={Inbox}
        title={`${status?.label ?? "这一列"}里还没有卡片`}
        message={
          board.canAdd && statusName === openStatus(board)
            ? "点右边的加号新增一张。"
            : board.external
              ? "别的列里的卡片可以滑动过来，或者到详情里改状态。"
              : "在别的列里左滑卡片，或者到详情里改状态。"
        }
        action={elsewhere ? `去${elsewhere.label}看看` : undefined}
        onAction={() => selectStatus(elsewhere?.name ?? null)}
      />
    )
  } else {
    body = <div className="flex flex-col gap-2 px-4 pt-2 pb-4">{shown.map(cardNode)}</div>
  }

  const detail = openCard && (
    <CardDetail
      board={board}
      card={openCard}
      readOnly={readOnly}
      onClose={() => setOpenId(null)}
      onPatch={(input) => store.patch(boardKey, openCard.id, input)}
      onFetchTitle={() => store.fetchTitle(boardKey, openCard.id)}
      onEdit={() => setForm({ open: true, card: openCard })}
      onDelete={() => askDelete(openCard)}
      onOpenDraft={() => openNote(openCard)}
      onOpenFolder={(kind) => void openFolder(openCard, kind)}
    />
  )

  return (
    <div className="flex h-full flex-col" aria-hidden={!active}>
      {banner}
      {!frame.kanban && (
        <div className="px-4 pt-2">
          <StatusBar board={board} counts={counts} value={statusName} onChange={selectStatus} showCounts={!frame.tiny} />
        </div>
      )}
      <div className="px-4 pt-2">
        <FilterRow
          board={board}
          filters={ui.filters}
          onFilters={() => setFilterOpen(true)}
          search={ui.search}
          onSearch={(search) => setUi({ search })}
          searching={searching}
          onSearching={setSearching}
          compact={frame.compact}
          wide={frame.wide}
          syncing={syncing}
          onSync={() => void store.syncTasks(true)}
          onAdd={() => setForm({ open: true, card: null })}
        />
      </div>
      {searching && !frame.wide && (
        <div className="px-4 pt-2">
          <label className="flex h-8 items-center gap-2 rounded-[10px] border border-line bg-card px-2.5">
            <Search size={15} className="shrink-0 text-label-secondary" aria-hidden />
            <input
              value={ui.search}
              onChange={(event) => setUi({ search: event.target.value })}
              placeholder="搜索标题与备注"
              aria-label="搜索标题与备注"
              className="min-w-0 flex-1 bg-transparent text-[14px] outline-none placeholder:text-label-secondary"
            />
            {ui.search && (
              <button
                type="button"
                aria-label="清除搜索"
                onClick={() => setUi({ search: "" })}
                className="flex size-6 shrink-0 items-center justify-center rounded-full text-label-secondary"
              >
                <X size={14} strokeWidth={2.6} aria-hidden />
              </button>
            )}
          </label>
        </div>
      )}
      {lanes ?? (
        <div ref={listRef} className="no-scrollbar min-h-0 flex-1 overflow-y-auto overscroll-contain">
          {body}
        </div>
      )}

      <FilterSheet
        open={filterOpen}
        onOpenChange={setFilterOpen}
        board={board}
        filters={ui.filters}
        onChange={(filters) => setUi({ filters })}
        variant={frame.layout}
      />
      <Sheet open={openCard !== null} onOpenChange={(open) => !open && setOpenId(null)} title={openCard?.title ?? ""} variant={frame.layout} header={false}>
        {detail}
      </Sheet>
      <CardForm
        open={form.open}
        onOpenChange={(open) => setForm({ open, card: null })}
        board={board}
        card={form.card}
        variant={frame.layout}
        onSave={async (input) => {
          if (form.card) await store.patch(boardKey, form.card.id, input)
          else await store.create(boardKey, input)
        }}
      />
      <NoteSheet target={note} onClose={() => setNote(null)} variant={frame.layout} />
      <TokenSheet open={tokenOpen} onOpenChange={setTokenOpen} variant={frame.layout} task={task} onSave={store.saveToken} />
      <IosAlert
        open={confirmDelete !== null}
        onOpenChange={(open) => !open && setConfirmDelete(null)}
        title={`删除「${confirmDelete?.title ?? ""}」？`}
        message="删除后无法恢复。"
        actions={[
          { label: "删除", destructive: true, onClick: () => void deleteCard() },
          { label: "取消", cancel: true },
        ]}
      />
      <IosAlert
        open={alert !== null}
        onOpenChange={(open) => !open && setAlert(null)}
        title="打不开"
        message={alert ?? ""}
        actions={[{ label: "知道了", cancel: true }]}
      />
    </div>
  )
}
