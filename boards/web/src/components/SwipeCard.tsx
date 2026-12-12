/**
 * One card in the list.
 *
 * A touch slides the card left or right towards the next or the previous
 * status of the swipe line. Letting go past eighty points moves the card,
 * short of it the card springs back. A mouse drags a card onto another
 * column instead. A long press or a right click opens a menu with
 * everything else a card can do.
 */

import { useRef, useState, type DragEvent, type MouseEvent, type PointerEvent as ReactPointerEvent } from "react"
import { animate, motion, useDragControls, useMotionValue, useTransform } from "motion/react"
import { ArrowLeft, ArrowRight, ExternalLink, Sparkles } from "lucide-react"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuSub,
  DropdownMenuSubContent,
  DropdownMenuSubTrigger,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { TagChip } from "@/components/parts"
import { LEAVE, LONG_PRESS_MS, SETTLE, SWIPE_TRIGGER } from "@/lib/motion"
import { barColor, cardTags, cardTail, hasForm, neighbors, openExternal, safeUrl, shortCode } from "@/lib/present"
import type { Board, Card, Platform, Status } from "@/lib/types"
import { cn } from "@/lib/utils"

/** A finger that moves further than this has started swiping, not pressing. */
const PRESS_SLOP = 8

export function SwipeCard({
  board,
  card,
  platform,
  readOnly,
  selected,
  compact,
  onSelect,
  onMove,
  onEdit,
  onDelete,
  onDragStarted,
  onDragStopped,
}: {
  board: Board
  card: Card
  platform: Platform
  /** The panel is narrow, which leaves no room for the tags that say a value is unset. */
  compact: boolean
  /** The board cannot be written to right now, so nothing on the card moves it. */
  readOnly: boolean
  selected: boolean
  onSelect: (card: Card) => void
  onMove: (card: Card, status: string | null) => void
  onEdit: (card: Card) => void
  onDelete: (card: Card) => void
  /** A mouse picked the card up, which lets the columns receive it. */
  onDragStarted?: () => void
  /** A mouse drag of the card ended, whether it landed on a column or was given up. */
  onDragStopped?: () => void
}) {
  const frame = useRef<HTMLDivElement>(null)
  const x = useMotionValue(0)
  const controls = useDragControls()
  const { next, previous } = neighbors(board, card)
  const swipeable = !readOnly && (next !== null || previous !== null)
  // A mouse can carry any card to any column, so a side status is draggable where it cannot be swiped.
  const draggable = platform === "desktop" && !readOnly
  const [dragging, setDragging] = useState(false)
  const [menuOpen, setMenuOpen] = useState(false)
  const [anchor, setAnchor] = useState({ x: 0, y: 0 })
  const suppressClick = useRef(false)
  const pressTimer = useRef<number | undefined>(undefined)
  const origin = useRef<{ x: number; y: number } | null>(null)

  const nextOpacity = useTransform(x, [-64, 0], [1, 0])
  const previousOpacity = useTransform(x, [0, 64], [0, 1])

  const tags = cardTags(board, card, compact)
  const tail = cardTail(board, card)
  const bar = barColor(board, card)
  const url = safeUrl(card.fields.url)
  // A study section has nothing outside to open, and a draft is read inside the panel.
  const openable = url !== null && (board.key === "input" || board.key === "task")
  const menuHasMove = !readOnly && board.statuses.length > 0
  const menuHasContent = Boolean(url) || (!readOnly && hasForm(board)) || menuHasMove

  const openMenu = (clientX: number, clientY: number) => {
    if (!menuHasContent) return
    const bounds = frame.current?.getBoundingClientRect()
    setAnchor({ x: clientX - (bounds?.left ?? 0), y: clientY - (bounds?.top ?? 0) })
    setMenuOpen(true)
  }

  const cancelPress = () => window.clearTimeout(pressTimer.current)

  const onPointerDown = (event: ReactPointerEvent) => {
    suppressClick.current = false
    if (event.pointerType === "mouse") return
    if (swipeable) void controls.start(event)
    origin.current = { x: event.clientX, y: event.clientY }
    cancelPress()
    pressTimer.current = window.setTimeout(() => {
      // A finger that has rested on the card opens the menu where it rests.
      if (Math.abs(x.get()) > 6) return
      suppressClick.current = true
      void animate(x, 0, SETTLE)
      openMenu(event.clientX, event.clientY)
    }, LONG_PRESS_MS)
  }

  const onPointerMove = (event: ReactPointerEvent) => {
    if (origin.current && Math.hypot(event.clientX - origin.current.x, event.clientY - origin.current.y) > PRESS_SLOP) {
      cancelPress()
      // Once the finger means to swipe or scroll, lifting it is an ordinary click again.
      suppressClick.current = false
    }
  }

  const onDragEnd = () => {
    const offset = x.get()
    // A finger that dragged the card did not click it, even when the card springs back.
    if (Math.abs(offset) > 6) suppressClick.current = true
    if (offset <= -SWIPE_TRIGGER && next) leave(-1, next)
    else if (offset >= SWIPE_TRIGGER && previous) leave(1, previous)
    else void animate(x, 0, SETTLE)
  }

  /** Slide the card out of the list, then hand it to its new status. */
  const leave = (direction: 1 | -1, target: Status) => {
    const distance = (frame.current?.offsetWidth ?? 320) + 32
    animate(x, direction * distance, LEAVE).then(() => {
      x.set(0)
      onMove(card, target.name)
    })
  }

  const onContextMenu = (event: MouseEvent) => {
    event.preventDefault()
    openMenu(event.clientX, event.clientY)
  }

  const onDragStart = (event: DragEvent) => {
    event.dataTransfer.setData("text/plain", card.id)
    event.dataTransfer.effectAllowed = "move"
    setDragging(true)
    onDragStarted?.()
  }

  const onMouseDragEnd = () => {
    setDragging(false)
    onDragStopped?.()
  }

  const reach = (frame.current?.offsetWidth ?? 320) * 0.72

  return (
    <div
      ref={frame}
      className={cn("relative", dragging && "opacity-35")}
      draggable={draggable}
      onDragStart={onDragStart}
      onDragEnd={onMouseDragEnd}
      onContextMenu={onContextMenu}
    >
      <div aria-hidden className="absolute inset-0 overflow-hidden rounded-[12px]">
        {next && (
          <motion.div
            style={{ opacity: nextOpacity, background: `color-mix(in srgb, ${next.color} 26%, white)` }}
            className="absolute inset-0 flex items-center justify-end gap-2 pr-4"
          >
            <span className="text-[15px] font-semibold text-label">{next.label}</span>
            <span className="flex size-6 items-center justify-center rounded-full" style={{ background: next.color }}>
              <ArrowRight size={15} strokeWidth={2.6} className="text-white" />
            </span>
          </motion.div>
        )}
        {previous && (
          <motion.div
            style={{ opacity: previousOpacity, background: "#e4e4e7" }}
            className="absolute inset-0 flex items-center justify-start gap-2 pl-4"
          >
            <span className="flex size-6 items-center justify-center rounded-full bg-label">
              <ArrowLeft size={15} strokeWidth={2.6} className="text-white" />
            </span>
            <span className="text-[15px] font-semibold text-label">{previous.label}</span>
          </motion.div>
        )}
      </div>

      <motion.div
        role="button"
        tabIndex={0}
        aria-label={card.title}
        aria-current={selected || undefined}
        onClick={() => {
          if (suppressClick.current) return
          onSelect(card)
        }}
        onKeyDown={(event) => {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault()
            onSelect(card)
          }
        }}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={cancelPress}
        onPointerCancel={cancelPress}
        onDragEnd={onDragEnd}
        drag="x"
        dragDirectionLock
        dragListener={false}
        dragControls={controls}
        dragConstraints={{ left: swipeable && next ? -reach : 0, right: swipeable && previous ? reach : 0 }}
        dragElastic={0.6}
        dragMomentum={false}
        style={{ x, touchAction: "pan-y" }}
        className={cn(
          "no-callout @container relative rounded-[12px] border bg-card select-none outline-none focus-visible:ring-2 focus-visible:ring-brand/40",
          draggable ? "cursor-grab active:cursor-grabbing" : "cursor-pointer",
          selected ? "border-brand ring-2 ring-brand/25" : "border-line hover:border-line-strong",
        )}
      >
        {bar && (
          <span
            aria-hidden
            className="absolute top-[11px] bottom-[11px] left-0 w-[3px] rounded-full"
            style={{ background: bar }}
          />
        )}
        <div className="px-3 pt-[14px] pb-[14px]">
          <h3 className="line-clamp-2 text-[15px] leading-5 font-semibold text-label">{card.title}</h3>
          {/* A card in a narrow desktop column drops the word of the open button, so its tags keep their room. */}
          <div className="mt-2 flex items-center gap-[5px]">
            <div className="flex min-w-0 items-center gap-[5px] overflow-hidden">
              {/* The number leads the row and never gives way, so a card can always be named to the Agent. */}
              <span className="tabular shrink-0 text-[11px] leading-4 font-bold text-[#a6a6ae]">{shortCode(board, card)}</span>
              {/* A narrow card leaves out the tag its bar already shows, so the number, the other tags and the open button fit on the row. */}
              {tags.map((tag, index) => (
                <TagChip key={`${tag.text}-${index}`} tag={tag} className={tag.bar ? "@max-[260px]:hidden" : undefined} />
              ))}
              {tail && <span className="truncate pl-[2px] text-[11px] whitespace-nowrap text-label-tertiary">{tail}</span>}
              {card.source === "agent" && (
                <Sparkles size={12} aria-label="由 Agent 加入" className="shrink-0 text-brand" />
              )}
            </div>
            <span className="min-w-2 flex-1" />
            {openable && url && (
              <a
                href={url}
                target="_blank"
                rel="noopener noreferrer"
                draggable={false}
                aria-label={`打开 ${card.title}`}
                className="relative flex h-8 w-[76px] shrink-0 items-center justify-center gap-[3px] rounded-[10px] bg-brand-soft text-[12px] font-semibold text-brand-ink transition-colors before:absolute before:inset-x-0 before:-inset-y-[6px] before:content-[''] hover:bg-brand/20 @max-[260px]:w-9"
              >
                <span className="@max-[260px]:hidden">打开</span>
                <ExternalLink size={12} strokeWidth={2.4} aria-hidden />
              </a>
            )}
          </div>
        </div>
      </motion.div>

      <DropdownMenu open={menuOpen} onOpenChange={setMenuOpen}>
        <DropdownMenuTrigger asChild>
          <span aria-hidden style={{ position: "absolute", left: anchor.x, top: anchor.y, width: 1, height: 1 }} />
        </DropdownMenuTrigger>
        <DropdownMenuContent className="w-48 rounded-[14px] p-1 text-[15px]">
          {url && <DropdownMenuItem onSelect={() => openExternal(url)}>打开</DropdownMenuItem>}
          {!readOnly && hasForm(board) && <DropdownMenuItem onSelect={() => onEdit(card)}>编辑</DropdownMenuItem>}
          {menuHasMove && (
            <DropdownMenuSub>
              <DropdownMenuSubTrigger>移动到</DropdownMenuSubTrigger>
              <DropdownMenuSubContent className="w-44 rounded-[14px] p-1">
                {board.statuses.map((status) => (
                  <DropdownMenuItem
                    key={status.label}
                    disabled={status.name === card.status}
                    onSelect={() => onMove(card, status.name)}
                  >
                    {status.label}
                  </DropdownMenuItem>
                ))}
              </DropdownMenuSubContent>
            </DropdownMenuSub>
          )}
          {!readOnly && board.canDelete && (
            <>
              <DropdownMenuSeparator />
              <DropdownMenuItem variant="destructive" onSelect={() => onDelete(card)}>
                删除
              </DropdownMenuItem>
            </>
          )}
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  )
}
