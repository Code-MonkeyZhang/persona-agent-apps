/** The row under the status strip: a capsule per filter, then search and add. */

import { ChevronDown, Ellipsis, Plus, RefreshCw, Search, X } from "lucide-react"
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { UNSET, optionOf } from "@/lib/present"
import type { Board, Field } from "@/lib/types"
import { cn } from "@/lib/utils"

/** The word a capsule shows for the value a filter is set to. */
export function filterLabel(field: Field, value: string | null): string {
  if (value === null) return "全部"
  if (value === UNSET) return field.noneLabel
  return optionOf(field, value)?.label ?? value
}

function Capsule({
  field,
  value,
  onClick,
  terse = false,
}: {
  field: Field
  value: string | null
  onClick: () => void
  /** A terse capsule leaves the word for off out, which is what makes room for a third one. */
  terse?: boolean
}) {
  const active = value !== null
  const label = filterLabel(field, value)
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={`${field.label}筛选，当前是${filterLabel(field, value)}`}
      className={cn(
        "flex h-8 min-w-0 shrink-0 items-center gap-[5px] rounded-full border border-line-strong bg-card pr-2 pl-[11px] transition-colors",
        "hover:bg-fill-2 active:bg-fill",
        active && "border-brand/40",
      )}
    >
      <span className="text-[12px] text-label-secondary">{field.label}</span>
      {!(terse && !active) && (
        <span className={cn("truncate text-[13px] font-semibold", active ? "text-brand-ink" : "text-label")}>{label}</span>
      )}
      <ChevronDown size={14} strokeWidth={2.4} className="shrink-0 text-label-secondary" aria-hidden />
    </button>
  )
}

export function FilterRow({
  board,
  filters,
  onFilters,
  search,
  onSearch,
  searching,
  onSearching,
  compact,
  wide,
  syncing,
  onSync,
  onAdd,
}: {
  board: Board
  filters: Record<string, string | null>
  onFilters: () => void
  search: string
  onSearch: (search: string) => void
  searching: boolean
  onSearching: (searching: boolean) => void
  compact: boolean
  wide: boolean
  syncing: boolean
  onSync: () => void
  onAdd: () => void
}) {
  const filterable = board.fields.filter((field) => field.filterable)
  // A narrow panel keeps the first two filters as capsules and folds the rest away.
  const shown = compact ? filterable.slice(0, 2) : filterable
  const folded = compact ? filterable.slice(2) : []
  const hasSearch = search.trim() !== ""

  return (
    <div className="flex items-center gap-2">
      {shown.map((field, index) => (
        <Capsule key={field.key} field={field} value={filters[field.key] ?? null} onClick={onFilters} terse={index >= 2} />
      ))}

      {compact && (
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <button
              type="button"
              aria-label="更多"
              className={cn(
                "flex size-8 shrink-0 items-center justify-center rounded-full border border-line-strong bg-card transition-colors hover:bg-fill-2",
                (hasSearch || folded.some((field) => filters[field.key])) && "border-brand/40 text-brand-ink",
              )}
            >
              <Ellipsis size={16} aria-hidden />
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start" className="w-44 rounded-[14px] p-1 text-[15px]">
            {folded.map((field) => (
              <DropdownMenuItem key={field.key} onSelect={onFilters} className="h-11 justify-between">
                {field.label}
                <span className="text-[13px] text-label-secondary">{filterLabel(field, filters[field.key] ?? null)}</span>
              </DropdownMenuItem>
            ))}
            {folded.length > 0 && <div className="-mx-1 my-1 h-px bg-line" />}
            <DropdownMenuItem onSelect={() => onSearching(!searching)} className="h-11">
              <Search size={16} aria-hidden />
              {searching ? "收起搜索" : "搜索"}
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      )}

      <span className="min-w-0 flex-1" />

      {wide ? (
        <>
          <label className="flex h-8 min-w-[120px] flex-1 items-center gap-2 rounded-[10px] border border-line bg-card px-2.5">
            <Search size={15} className="shrink-0 text-label-secondary" aria-hidden />
            <input
              value={search}
              onChange={(event) => onSearch(event.target.value)}
              placeholder="搜索标题与备注"
              aria-label="搜索标题与备注"
              className="min-w-0 flex-1 bg-transparent text-[13px] outline-none placeholder:text-label-secondary"
            />
            {search && (
              <button type="button" aria-label="清除搜索" onClick={() => onSearch("")} className="flex size-5 shrink-0 items-center justify-center rounded-full text-label-secondary">
                <X size={14} strokeWidth={2.6} aria-hidden />
              </button>
            )}
          </label>
          {board.canAdd && (
            <button
              type="button"
              onClick={onAdd}
              className="flex h-8 shrink-0 items-center gap-1 rounded-[8px] bg-brand px-3 text-[13px] font-semibold text-white transition-colors hover:bg-brand-strong active:opacity-80"
            >
              <Plus size={16} strokeWidth={2.4} aria-hidden />
              新增
            </button>
          )}
          {board.external && (
            <button
              type="button"
              onClick={onSync}
              disabled={syncing}
              className="flex h-8 shrink-0 items-center gap-1 rounded-[8px] border border-line-strong bg-card px-3 text-[13px] font-semibold text-label transition-colors hover:bg-fill-2 disabled:opacity-50"
            >
              <RefreshCw size={14} className={syncing ? "animate-spin" : undefined} aria-hidden />
              {syncing ? "同步中" : "同步"}
            </button>
          )}
        </>
      ) : (
        <>
          {!compact && (
            <button
              type="button"
              aria-label={searching ? "收起搜索" : "搜索"}
              aria-pressed={searching || hasSearch}
              onClick={() => onSearching(!searching)}
              className={cn(
                "flex size-7 shrink-0 items-center justify-center rounded-full border border-line-strong bg-card transition-colors hover:bg-fill-2",
                (searching || hasSearch) && "border-brand/40 text-brand-ink",
              )}
            >
              <Search size={14} aria-hidden />
            </button>
          )}
          {board.canAdd && (
            <button
              type="button"
              aria-label="新增卡片"
              onClick={onAdd}
              className="flex size-8 shrink-0 items-center justify-center rounded-full bg-brand text-white transition-colors hover:bg-brand-strong active:opacity-80"
            >
              <Plus size={18} strokeWidth={2.4} aria-hidden />
            </button>
          )}
        </>
      )}
    </div>
  )
}
