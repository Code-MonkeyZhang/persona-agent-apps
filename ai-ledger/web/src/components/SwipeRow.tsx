/** One ledger entry in the list of the ledger tab. */

import { animate, motion, useDragControls, useMotionValue, useTransform, type PanInfo } from "motion/react"
import { Sparkles, Trash2 } from "lucide-react"
import { AmountLabel, CategoryBadge, IconButton } from "@/components/parts"
import { KIND_TITLE, formatted, timeLabel } from "@/lib/format"
import { SETTLE } from "@/lib/motion"
import type { Category, Transaction } from "@/lib/types"

/** How far the row slides left to uncover the delete button. */
const REVEAL_WIDTH = 84
/** The share of that distance a swipe has to cover before the row stays open. */
const OPEN_AT = 0.45

/** A touch slides the row left to uncover delete, a mouse gets the same button on hover. */
export function SwipeRow({ item, category, onEdit, onDelete }: { item: Transaction; category: Category | undefined; onEdit: () => void; onDelete: () => void }) {
  const x = useMotionValue(0)
  const controls = useDragControls()
  const uncovered = useTransform(x, (value) => (value < -1 ? 1 : 0))

  const close = () => animate(x, 0, SETTLE)

  /** Keep the row open once a swipe went far enough, counting what its momentum would have added. */
  const settle = (info: PanInfo) => (x.get() + info.offset.x * 0.3 < -REVEAL_WIDTH * OPEN_AT ? animate(x, -REVEAL_WIDTH, SETTLE) : close())

  return (
    <div id={`tx-${item.id}`} className="relative overflow-hidden bg-card">
      <motion.button
        type="button"
        aria-label={`删除明细：${item.title}`}
        onClick={onDelete}
        style={{ width: REVEAL_WIDTH, opacity: uncovered }}
        className="absolute inset-y-0 right-0 flex flex-col items-center justify-center gap-1 bg-ios-red text-white"
      >
        <Trash2 size={18} fill="currentColor" aria-hidden />
        <span className="text-[12px] font-bold">删除</span>
      </motion.button>
      <motion.div
        role="button"
        tabIndex={0}
        aria-label={`${item.title}，${KIND_TITLE[item.kind]}${formatted(item.amountMinor)}`}
        onClick={() => (x.get() < 0 ? void close() : onEdit())}
        onKeyDown={(event) => {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault()
            onEdit()
          }
        }}
        onPointerDown={(event) => {
          // Swiping belongs to touch and pen, a mouse reveals delete on hover instead.
          if (event.pointerType !== "mouse") void controls.start(event)
        }}
        onDragEnd={(_, info) => void settle(info)}
        drag="x"
        dragDirectionLock
        dragListener={false}
        dragControls={controls}
        dragConstraints={{ left: -REVEAL_WIDTH, right: 0 }}
        dragMomentum={false}
        style={{ x, touchAction: "pan-y" }}
        className="group relative flex min-h-[68px] cursor-pointer items-center gap-3 bg-card pl-4 select-none"
      >
        <CategoryBadge category={category} />
        <div className="min-w-0 flex-1">
          <div className="truncate text-[17px] leading-[22px]">{item.title}</div>
          <div className="flex items-center gap-1.5 text-[12px] text-label-secondary">
            <span className="truncate">{category?.name ?? "已停用分类"}</span>
            <span className="shrink-0">{timeLabel(new Date(item.occurredAt))}</span>
            {item.source === "agent" && <Sparkles size={12} aria-label="由 Agent 记入" />}
          </div>
        </div>
        <AmountLabel minor={item.amountMinor} kind={item.kind} className="pr-4 [@media(hover:hover)]:pr-1" />
        <span className="hidden w-9 shrink-0 [@media(hover:hover)]:block">
          <IconButton label={`删除明细：${item.title}`} onClick={onDelete} className="invisible text-ios-red group-hover:visible">
            <Trash2 size={16} />
          </IconButton>
        </span>
        <div aria-hidden className="absolute right-0 bottom-0 left-[72px] h-px bg-line" />
      </motion.div>
    </div>
  )
}
