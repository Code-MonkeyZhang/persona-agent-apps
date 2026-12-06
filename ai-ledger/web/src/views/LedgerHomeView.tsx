/** The ledger tab: month header, entries grouped by day, search and filter. */

import { useEffect, useMemo, useRef, useState } from "react"
import { BookText, Check, ChevronDown, ChevronLeft, ChevronRight, ListFilter, Plus, Search, X } from "lucide-react"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { EmptyLedgerState, IconButton, RollingAmount } from "@/components/parts"
import { IosAlert, Sheet } from "@/components/Sheet"
import { SwipeRow } from "@/components/SwipeRow"
import { ApiError } from "@/lib/api"
import { KIND_TITLE, dayHeaderLabel, dayKey, formatted, yearLabel } from "@/lib/format"
import { addMonths, monthWindow, startOfMonth } from "@/lib/time"
import type { AgentChange, Category, Kind, Summary, Transaction } from "@/lib/types"
import { cn } from "@/lib/utils"
import { useLedger, useTransactions } from "@/store/LedgerProvider"
import { TransactionEditor } from "./TransactionEditor"

const APP_TITLE = "账舟"

export function LedgerHomeView() {
  const { categoryMap, deleteTransaction, agentChange } = useLedger()
  const [selectedMonth, setSelectedMonth] = useState(() => startOfMonth(new Date()))
  const [search, setSearch] = useState("")
  const [filterKind, setFilterKind] = useState<Kind | null>(null)
  const [showMonthPicker, setShowMonthPicker] = useState(false)
  const [editor, setEditor] = useState<{ open: boolean; transaction: Transaction | null }>({ open: false, transaction: null })
  const [deleteError, setDeleteError] = useState<string | null>(null)

  const [start, end] = useMemo(() => monthWindow(selectedMonth), [selectedMonth])
  const rows = useTransactions(start, end)

  const visible = useMemo(() => {
    const keyword = search.trim().toLocaleLowerCase()
    return (rows ?? []).filter((item) => {
      if (filterKind && item.kind !== filterKind) return false
      if (!keyword) return true
      const haystack = [item.title, item.merchant, item.note, categoryMap[item.categoryID]?.name].filter(Boolean).join(" ")
      return haystack.toLocaleLowerCase().includes(keyword)
    })
  }, [rows, filterKind, search, categoryMap])

  const summary = useMemo(() => {
    const result: Summary = { expenseMinor: 0, incomeMinor: 0, balanceMinor: 0 }
    for (const item of visible) {
      if (item.kind === "expense") result.expenseMinor += item.amountMinor
      else result.incomeMinor += item.amountMinor
    }
    result.balanceMinor = result.incomeMinor - result.expenseMinor
    return result
  }, [visible])

  const groups = useMemo(() => {
    const byDay = new Map<string, Transaction[]>()
    for (const item of visible) {
      const key = dayKey(new Date(item.occurredAt))
      const bucket = byDay.get(key)
      if (bucket) bucket.push(item)
      else byDay.set(key, [item])
    }
    return [...byDay.entries()].sort(([a], [b]) => (a < b ? 1 : -1)) as [string, Transaction[]][]
  }, [visible])

  // An entry the Agent just posted or edited brings its month into view and scrolls into place.
  // Each signal is a new object, so the same entry is brought back on every write that touches it.
  const lastJump = useRef<AgentChange | null>(null)
  const pendingScroll = useRef<string | null>(null)
  useEffect(() => {
    if (!agentChange || agentChange.action === "delete" || lastJump.current === agentChange) return
    lastJump.current = agentChange
    const month = startOfMonth(new Date(agentChange.occurredAt))
    setSelectedMonth((current) => (current.getTime() === month.getTime() ? current : month))
    pendingScroll.current = agentChange.transactionId
  }, [agentChange])

  useEffect(() => {
    const id = pendingScroll.current
    if (!id || !rows) return
    pendingScroll.current = null
    const frame = requestAnimationFrame(() => {
      document.getElementById(`tx-${id}`)?.scrollIntoView({ block: "center", behavior: "smooth" })
    })
    return () => cancelAnimationFrame(frame)
  }, [rows])

  const remove = async (item: Transaction) => {
    try {
      await deleteTransaction(item.id)
    } catch (caught) {
      setDeleteError(caught instanceof ApiError ? caught.message : String(caught))
    }
  }

  return (
    <div className="flex h-full flex-col">
      <header className="shrink-0 bg-header">
        <div className="mx-auto grid h-11 w-full max-w-[760px] grid-cols-[1fr_auto_1fr] items-center px-2">
          <div className="flex items-center">
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <IconButton label="筛选明细">
                  <ListFilter size={22} fill={filterKind ? "currentColor" : "none"} />
                </IconButton>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="start" className="w-44 rounded-[14px] text-[17px]">
                <DropdownMenuItem onSelect={() => setFilterKind(null)} className="h-11 justify-between">
                  全部收支
                  {filterKind === null && <Check className="text-brand" />}
                </DropdownMenuItem>
                {(["expense", "income"] as Kind[]).map((kind) => (
                  <DropdownMenuItem key={kind} onSelect={() => setFilterKind(kind)} className="h-11 justify-between">
                    {KIND_TITLE[kind]}
                    {filterKind === kind && <Check className="text-brand" />}
                  </DropdownMenuItem>
                ))}
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
          <div className="truncate px-2 text-[17px] font-semibold">{APP_TITLE}</div>
          <div className="flex items-center justify-end">
            <IconButton label="手动记账" onClick={() => setEditor({ open: true, transaction: null })}>
              <Plus size={24} strokeWidth={2.2} />
            </IconButton>
          </div>
        </div>
        <div className="mx-auto w-full max-w-[760px] px-4 pb-2">
          <label className="flex h-9 items-center gap-2 rounded-[10px] bg-fill px-2.5">
            <Search size={16} className="shrink-0 text-label-secondary" aria-hidden />
            <input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="搜索标题、商户或备注"
              aria-label="搜索标题、商户或备注"
              className="min-w-0 flex-1 self-stretch bg-transparent text-[17px] outline-none placeholder:text-label-secondary"
            />
            {search && (
              <button type="button" aria-label="清除搜索" onClick={() => setSearch("")} className="-mr-1 flex size-6 shrink-0 items-center justify-center rounded-full text-label-secondary">
                <X size={16} strokeWidth={2.6} aria-hidden />
              </button>
            )}
          </label>
        </div>
      </header>

      <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain bg-page no-scrollbar">
        <div className="bg-header">
          <MonthHeader
            className="mx-auto w-full max-w-[760px]"
            month={selectedMonth}
            summary={summary}
            onShift={(steps) => setSelectedMonth(addMonths(selectedMonth, steps))}
            onPick={() => setShowMonthPicker(true)}
          />
        </div>
        <div className="mx-auto w-full max-w-[760px]">
          {groups.length === 0 ? (
            <div className="px-4">
              <EmptyLedgerState
                icon={BookText}
                title={search ? "没有匹配的明细" : "这个月还没有账目"}
                message={search ? "换个关键词或清除筛选再试试。" : "点右上角加号，手动记一笔。"}
              />
            </div>
          ) : (
            groups.map(([key, items]) => (
              <DaySection
                key={key}
                dayKey={key}
                items={items}
                categoryOf={(id) => categoryMap[id]}
                onEdit={(item) => setEditor({ open: true, transaction: item })}
                onDelete={(item) => void remove(item)}
              />
            ))
          )}
          <div className="h-3" />
        </div>
      </div>

      <YearMonthPicker
        open={showMonthPicker}
        onOpenChange={setShowMonthPicker}
        selected={selectedMonth}
        onSelect={setSelectedMonth}
      />
      <TransactionEditor open={editor.open} transaction={editor.transaction} onOpenChange={(open) => setEditor({ open, transaction: null })} />

      <IosAlert
        open={deleteError !== null}
        onOpenChange={() => setDeleteError(null)}
        title="无法删除明细"
        message={deleteError ?? "未知错误"}
        actions={[{ label: "知道了", cancel: true }]}
      />
    </div>
  )
}

/** Yellow area at the top: month navigation, the month's expense and an income and balance strip. */
function MonthHeader({ month, summary, onShift, onPick, className }: { month: Date; summary: Summary; onShift: (steps: number) => void; onPick: () => void; className?: string }) {
  return (
    <div className={cn("space-y-6 bg-header px-4 pt-3 pb-4", className)}>
      <div className="flex items-end gap-4">
        <IconButton label="上个月" onClick={() => onShift(-1)} className="mb-1 text-label">
          <ChevronLeft size={22} strokeWidth={2.4} />
        </IconButton>
        <button type="button" onClick={onPick} aria-label="选择月份" className="text-left">
          <div className="text-[12px] leading-tight text-label-secondary">{yearLabel(month)}</div>
          <div className="flex items-center gap-[5px] leading-none">
            <span className="font-rounded text-[33px] font-bold">{String(month.getMonth() + 1).padStart(2, "0")}</span>
            <ChevronDown size={12} strokeWidth={2.6} className="translate-y-0.5" />
          </div>
        </button>
        <div className="flex-1" />
        <div className="text-right">
          <div className="text-[12px] leading-tight text-label-secondary">本月支出</div>
          <RollingAmount minor={summary.expenseMinor} className="font-rounded text-[28px] font-bold leading-tight" />
        </div>
        <IconButton label="下个月" onClick={() => onShift(1)} className="mb-1 text-label">
          <ChevronRight size={22} strokeWidth={2.4} />
        </IconButton>
      </div>
      <div className="flex items-center rounded-[18px] bg-background/76 p-4">
        <SummaryCell title="收入" value={summary.incomeMinor} className="text-income" />
        <div aria-hidden className="h-8 w-px shrink-0 bg-line" />
        <SummaryCell title="结余" value={summary.balanceMinor} className="text-label" />
      </div>
    </div>
  )
}

function SummaryCell({ title, value, className }: { title: string; value: number; className: string }) {
  return (
    <div className="flex flex-1 flex-col items-center gap-1">
      <div className="text-[12px] text-label-secondary">{title}</div>
      <RollingAmount minor={Math.abs(value)} className={cn("text-[17px] font-semibold", className)} />
    </div>
  )
}

/** One day: a sticky caption with the day's totals and the entries below it. */
function DaySection({ dayKey: key, items, categoryOf, onEdit, onDelete }: {
  dayKey: string
  items: Transaction[]
  categoryOf: (id: string) => Category | undefined
  onEdit: (item: Transaction) => void
  onDelete: (item: Transaction) => void
}) {
  const day = new Date(`${key}T00:00:00`)
  let expense = 0
  let income = 0
  for (const item of items) {
    if (item.kind === "expense") expense += item.amountMinor
    else income += item.amountMinor
  }
  return (
    <section>
      <div className="thin-material sticky top-0 z-10 flex items-center gap-2 px-4 py-[9px] text-[12px] text-label-secondary">
        <span>{dayHeaderLabel(day)}</span>
        <span className="flex-1" />
        {expense > 0 && <span>支出 {formatted(expense)}</span>}
        {income > 0 && <span>收入 {formatted(income)}</span>}
      </div>
      <div className="bg-card">
        {items.map((item) => (
          <SwipeRow key={item.id} item={item} category={categoryOf(item.categoryID)} onEdit={() => onEdit(item)} onDelete={() => onDelete(item)} />
        ))}
      </div>
    </section>
  )
}

/** Year navigation over a grid of twelve months. */
function YearMonthPicker({ open, onOpenChange, selected, onSelect }: { open: boolean; onOpenChange: (open: boolean) => void; selected: Date; onSelect: (month: Date) => void }) {
  const [year, setYear] = useState(selected.getFullYear())
  useEffect(() => {
    if (open) setYear(selected.getFullYear())
  }, [open, selected])
  return (
    <Sheet open={open} onOpenChange={onOpenChange} title="选择年月" className="sm:max-w-[340px]" bodyClassName="px-4 pb-[max(env(safe-area-inset-bottom),16px)]">
      <div className="flex items-center pb-3">
        <IconButton label="上一年" onClick={() => setYear(year - 1)} className="text-label">
          <ChevronLeft size={20} strokeWidth={2.4} />
        </IconButton>
        <div className="flex-1 text-center text-[17px] font-semibold">{year}年</div>
        <IconButton label="下一年" onClick={() => setYear(year + 1)} className="text-label">
          <ChevronRight size={20} strokeWidth={2.4} />
        </IconButton>
      </div>
      <div className="grid grid-cols-3 gap-2">
        {Array.from({ length: 12 }, (_, index) => {
          const isSelected = year === selected.getFullYear() && index === selected.getMonth()
          return (
            <button
              key={index}
              type="button"
              aria-pressed={isSelected}
              onClick={() => {
                onSelect(new Date(year, index, 1))
                onOpenChange(false)
              }}
              className={cn(
                "min-h-[38px] rounded-[10px] text-[15px] transition-colors",
                isSelected ? "bg-brand font-bold text-black" : "bg-label/6 text-label hover:bg-label/10",
              )}
            >
              {index + 1}月
            </button>
          )
        })}
      </div>
    </Sheet>
  )
}
