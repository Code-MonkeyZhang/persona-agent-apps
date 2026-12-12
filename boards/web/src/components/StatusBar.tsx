/**
 * The strip that picks the column on show and counts every column.
 */

import { useEffect, useRef } from "react"
import { cn } from "@/lib/utils"
import type { Board } from "@/lib/types"


/** How the segments are laid out: four fit with a count in a pill, five with a plain count, more only by scrolling. */
function modeOf(count: number): "pill" | "plain" | "scroll" {
  return count <= 4 ? "pill" : count === 5 ? "plain" : "scroll"
}

export function StatusBar({
  board,
  counts,
  value,
  onChange,
  showCounts = true,
}: {
  board: Board
  /** How many cards each status holds, by label. */
  counts: Record<string, number>
  value: string | null
  onChange: (status: string | null) => void
  showCounts?: boolean
}) {
  const mode = modeOf(board.statuses.length)
  const scroller = useRef<HTMLDivElement>(null)

  // A strip wider than the panel keeps the selected segment in view.
  useEffect(() => {
    const container = scroller.current
    const element = container?.querySelector<HTMLElement>("[data-selected='true']")
    if (mode !== "scroll" || !container || !element) return
    container.scrollTo({ left: element.offsetLeft - (container.clientWidth - element.offsetWidth) / 2 })
  }, [mode, value, board.statuses.length])

  return (
    <div
      ref={scroller}
      className={cn("no-scrollbar relative h-9 rounded-[10px] bg-fill p-[2px]", mode === "scroll" && "overflow-x-auto")}
    >
      <div
        className={cn("h-8", mode === "scroll" ? "flex w-max" : "grid")}
        style={mode === "scroll" ? undefined : { gridTemplateColumns: `repeat(${board.statuses.length}, minmax(0, 1fr))` }}
      >
        {board.statuses.map((status) => {
          const selected = status.name === value
          const count = counts[status.label] ?? 0
          return (
            <button
              key={status.label}
              type="button"
              role="tab"
              aria-selected={selected}
              data-selected={selected}
              onClick={() => onChange(status.name)}
              className={cn(
                "relative flex h-8 min-w-0 items-center justify-center rounded-[8px] transition-colors",
                mode === "scroll" && "shrink-0 px-[7px] gap-[3px]",
                mode === "pill" && "gap-1",
                mode === "plain" && "gap-[3px]",
                selected ? "bg-card shadow-[0_1px_2px_rgba(0,0,0,0.08)]" : "hover:bg-fill-2",
              )}
            >
              <span
                className={cn(
                  "truncate font-semibold",
                  mode === "pill" ? "text-[13px]" : "text-[12px]",
                  selected ? "text-label" : status.side ? "text-label-secondary" : "text-[#52525b]",
                )}
              >
                {status.label}
              </span>
              {showCounts && mode === "pill" && (
                <span
                  className="tabular h-[18px] min-w-[18px] rounded-full px-[5px] text-[11px] leading-[18px] font-semibold"
                  style={{ background: selected ? "var(--fill)" : "var(--fill-2)", color: count ? status.color : "#aeaeb2" }}
                >
                  {count}
                </span>
              )}
              {showCounts && mode !== "pill" && (
                <span
                  className="tabular text-[11px] font-semibold"
                  style={{ color: count ? (status.side ? "#a1a1aa" : status.color) : "#aeaeb2" }}
                >
                  {count}
                </span>
              )}
            </button>
          )
        })}
      </div>
    </div>
  )
}
