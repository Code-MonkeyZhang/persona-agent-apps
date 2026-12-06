/** The analytics tab: period navigation, trend, category mix, ranking and income against expense. */

import { useMemo, useState } from "react"
import { ChevronDown, ChevronLeft, ChevronRight, TrendingDown } from "lucide-react"
import { Donut, TrendChart, Bar, type DonutSlice, type TrendBucket } from "@/components/charts"
import { AmountLabel, BarButton, CategoryBadge, EmptyLedgerState, IconButton, LedgerCard, PeriodSegment, RollingAmount } from "@/components/parts"
import { Sheet } from "@/components/Sheet"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover"
import { KIND_TITLE, currency, dayKey, formatted, percent, shortDateTime } from "@/lib/format"
import { hexColor } from "@/lib/sfSymbols"
import { periodTitle, periodWindow, shiftPeriod } from "@/lib/time"
import type { Category, Kind, Period, Transaction } from "@/lib/types"
import { cn } from "@/lib/utils"
import { useLedger, useTransactions } from "@/store/LedgerProvider"

const PERIODS: readonly { value: Period; label: string }[] = [
  { value: "week", label: "周" },
  { value: "month", label: "月" },
  { value: "year", label: "年" },
]

interface CategorySlice {
  categoryID: string
  name: string
  colorHex: string
  amountMinor: number
  percentage: number
}

export function AnalyticsView() {
  const { categoryMap } = useLedger()
  const [kind, setKind] = useState<Kind>("expense")
  const [period, setPeriod] = useState<Period>("month")
  const [anchor, setAnchor] = useState(() => new Date())
  const [pickerOpen, setPickerOpen] = useState(false)
  const [slice, setSlice] = useState<CategorySlice | null>(null)

  const [start, end] = useMemo(() => periodWindow(anchor, period), [anchor, period])
  const rows = useTransactions(start, end)
  const loaded = rows !== undefined
  const selected = (rows ?? []).filter((item) => item.kind === kind)

  const total = selected.reduce((sum, item) => sum + item.amountMinor, 0)
  const buckets = useMemo(() => buildBuckets(start, end, period, selected), [start, end, period, selected])
  const average = buckets.length > 0 ? Math.floor(total / buckets.length) : 0
  const slices = useMemo(() => {
    const totals = new Map<string, number>()
    for (const item of selected) totals.set(item.categoryID, (totals.get(item.categoryID) ?? 0) + item.amountMinor)
    return [...totals].map(([categoryID, amountMinor]) => {
      const category: Category | undefined = categoryMap[categoryID]
      return {
        categoryID,
        name: category?.name ?? "已停用分类",
        colorHex: category?.colorHex ?? "888888",
        amountMinor,
        percentage: total === 0 ? 0 : amountMinor / total,
      }
    }).sort((a, b) => b.amountMinor - a.amountMinor)
  }, [selected, categoryMap, total])

  const expense = (rows ?? []).filter((item) => item.kind === "expense").reduce((sum, item) => sum + item.amountMinor, 0)
  const income = (rows ?? []).filter((item) => item.kind === "income").reduce((sum, item) => sum + item.amountMinor, 0)
  const comparisonMax = Math.max(expense, income)
  const largest = slices[0]?.amountMinor ?? 1
  const title = periodTitle(start, end, period)
  const now = new Date()
  const atCurrentPeriod = periodWindow(now, period)[0].getTime() === start.getTime()
  const sliceRows = slice && loaded ? (rows ?? []).filter((item) => item.categoryID === slice.categoryID) : []

  const donut: DonutSlice[] = slices.slice(0, 6).map((item) => ({
    name: item.name,
    colorHex: hexColor(item.colorHex),
    amountMinor: item.amountMinor,
    share: item.percentage,
  }))

  return (
    <div className="flex h-full flex-col bg-page">
      <header className="shrink-0 bg-header">
        <div className="mx-auto flex w-full max-w-[760px] flex-col gap-4 px-4 pt-3 pb-4">
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <button type="button" aria-label={`选择类型，当前${KIND_TITLE[kind]}`} className="flex w-fit items-center gap-1.5 text-left text-[22px] font-bold text-label">
                {KIND_TITLE[kind]}
                <ChevronDown size={14} strokeWidth={2.6} />
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start" className="w-32 rounded-[14px] text-[17px]">
              {(["expense", "income"] as Kind[]).map((option) => (
                <DropdownMenuItem key={option} onSelect={() => setKind(option)} className="h-11">
                  {KIND_TITLE[option]}
                </DropdownMenuItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
          <PeriodSegment value={period} onChange={setPeriod} options={PERIODS} className="mx-auto w-full max-w-[360px]" />
        </div>
      </header>

      <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain no-scrollbar">
        <div className="@container mx-auto flex w-full max-w-[760px] flex-col gap-4 px-4 pt-4 pb-8">
          <div className="flex items-center px-6">
            <IconButton label="上一个周期" onClick={() => setAnchor(shiftPeriod(anchor, period, -1))} className="text-label">
              <ChevronLeft size={20} strokeWidth={2.4} />
            </IconButton>
            <div className="flex-1" />
            <Popover open={pickerOpen} onOpenChange={setPickerOpen}>
              <PopoverTrigger asChild>
                <button type="button" aria-label={`选择月份，当前${title}`} className="flex items-center gap-[5px] py-1 text-[17px] font-semibold text-label">
                  {title}
                  <ChevronDown size={12} strokeWidth={2.6} />
                </button>
              </PopoverTrigger>
              <PopoverContent align="center" sideOffset={8} className="w-[300px] rounded-[16px] p-3">
                <MonthGrid
                  anchor={anchor}
                  onPick={(month) => {
                    setAnchor(month)
                    setPeriod("month")
                    setPickerOpen(false)
                  }}
                />
              </PopoverContent>
            </Popover>
            <div className="flex-1" />
            <IconButton
              label="下一个周期"
              onClick={() => setAnchor(shiftPeriod(anchor, period, 1))}
              disabled={end.getTime() > now.getTime() && atCurrentPeriod}
              className="text-label"
            >
              <ChevronRight size={20} strokeWidth={2.4} />
            </IconButton>
          </div>

          <div className="grid gap-4 @[40rem]:grid-cols-2">
            <LedgerCard className="@[40rem]:col-span-2">
              <div className="flex flex-col gap-3">
                <div className="flex items-baseline justify-between">
                  <div className="flex flex-col gap-[3px]">
                    <div className="text-[12px] text-label-secondary">总{KIND_TITLE[kind]}</div>
                    <RollingAmount minor={total} yuan className="text-[22px] font-bold" />
                  </div>
                  <div className="flex flex-col items-end gap-[3px]">
                    <div className="text-[12px] text-label-secondary">平均值</div>
                    <RollingAmount minor={average} yuan className="text-[15px] font-semibold" />
                  </div>
                </div>
                <TrendChart buckets={buckets} average={average} period={period} label={`${title}${KIND_TITLE[kind]}趋势，总额${currency(total)}`} />
              </div>
            </LedgerCard>

            {total === 0 ? (
              <div className="@[40rem]:col-span-2">
                <EmptyLedgerState icon={TrendingDown} title={`这个周期还没有${KIND_TITLE[kind]}`} message="新增明细后，趋势和分类排行会自动出现。" />
              </div>
            ) : (
              <>
                <LedgerCard>
                  <div className="flex flex-col gap-4">
                    <div className="text-[17px] font-semibold">分类构成</div>
                    <div className="flex items-center gap-6">
                      <Donut slices={donut}>
                        {(active) =>
                          active ? (
                            <>
                              <div className="max-w-[78px] truncate text-[12px] text-label-secondary">{active.name}</div>
                              <div className="text-[15px] font-semibold tabular">{formatted(active.amountMinor)}</div>
                              <div className="text-[12px] text-label-secondary tabular">{percent(active.share)}</div>
                            </>
                          ) : (
                            <>
                              <div className="text-[12px] text-label-secondary">{KIND_TITLE[kind]}</div>
                              <RollingAmount minor={total} className="text-[17px] font-semibold" />
                            </>
                          )
                        }
                      </Donut>
                      <div className="flex min-w-0 flex-1 flex-col gap-[9px]">
                        {slices.slice(0, 5).map((item) => (
                          <div key={item.categoryID} className="flex items-center gap-[7px] text-[12px]">
                            <span aria-hidden className="size-2 shrink-0 rounded-full" style={{ background: hexColor(item.colorHex) }} />
                            <span className="min-w-0 flex-1 truncate">{item.name}</span>
                            <span className="tabular text-label-secondary">{percent(item.percentage)}</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  </div>
                </LedgerCard>

                <LedgerCard>
                  <div className="flex flex-col gap-4">
                    <div className="text-[20px] font-bold">{KIND_TITLE[kind]}排行榜</div>
                    {slices.map((item, index) => (
                      <div key={item.categoryID}>
                        {index > 0 && <div aria-hidden className="mb-4 ml-[54px] h-px bg-line" />}
                        <button
                          type="button"
                          onClick={() => setSlice(item)}
                          className="flex w-full items-center gap-3 rounded-[10px] text-left transition-colors hover:bg-label/5 active:bg-label/10"
                        >
                          <CategoryBadge category={categoryMap[item.categoryID]} size={42} />
                          <div className="flex min-w-0 flex-1 flex-col gap-2">
                            <div className="flex items-baseline text-[15px]">
                              <span className="min-w-0 truncate">{item.name}</span>
                              <span className="ml-1.5 shrink-0 text-label-secondary tabular">{percent(item.percentage)}</span>
                              <span className="flex-1" />
                              <span className="tabular">{formatted(item.amountMinor)}</span>
                            </div>
                            <Bar value={item.amountMinor} maximum={largest} color="var(--brand)" />
                          </div>
                        </button>
                      </div>
                    ))}
                  </div>
                </LedgerCard>

                <LedgerCard className="@[40rem]:col-span-2">
                  <div className="flex flex-col gap-3">
                    <div className="text-[17px] font-semibold">收支对比</div>
                    <ComparisonBar title="收入" value={income} maximum={comparisonMax} color="var(--income)" />
                    <ComparisonBar title="支出" value={expense} maximum={comparisonMax} color="var(--expense)" />
                  </div>
                </LedgerCard>
              </>
            )}
          </div>
        </div>
      </div>

      <Sheet
        open={slice !== null}
        onOpenChange={(next) => {
          if (!next) setSlice(null)
        }}
        title={slice?.name ?? ""}
        trailing={
          <BarButton onClick={() => setSlice(null)}>
            完成
          </BarButton>
        }
      >
        <div className="mx-auto w-full max-w-[560px] pb-[max(env(safe-area-inset-bottom),16px)]">
          {sliceRows.length === 0 ? (
            <p className="px-4 py-3 text-[15px] text-label-secondary">这个周期没有这一类的明细。</p>
          ) : (
            sliceRows.map((item, index) => (
              <div key={item.id} className={cn("flex items-center gap-3 px-4 py-2.5", index > 0 && "border-t border-line")}>
                <div className="min-w-0 flex-1">
                  <div className="truncate text-[17px]">{item.title}</div>
                  <div className="text-[12px] text-label-secondary">{shortDateTime(new Date(item.occurredAt))}</div>
                </div>
                <AmountLabel minor={item.amountMinor} kind={item.kind} />
              </div>
            ))
          )}
        </div>
      </Sheet>
    </div>
  )
}

function ComparisonBar({ title, value, maximum, color }: { title: string; value: number; maximum: number; color: string }) {
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-baseline text-[15px]">
        <span>{title}</span>
        <span className="flex-1" />
        <span className="tabular">{currency(value)}</span>
      </div>
      <Bar value={value} maximum={maximum} color={color} height={9} />
    </div>
  )
}

/** One bucket per day, or per month when the period is a year. */
function buildBuckets(start: Date, end: Date, period: Period, rows: Transaction[]): TrendBucket[] {
  const monthly = period === "year"
  const buckets: TrendBucket[] = []
  const totals = new Map<string, number>()
  for (const item of rows) {
    const moment = new Date(item.occurredAt)
    const key = monthly ? `${moment.getFullYear()}-${moment.getMonth()}` : dayKey(moment)
    totals.set(key, (totals.get(key) ?? 0) + item.amountMinor)
  }
  const cursor = new Date(start)
  while (cursor < end) {
    const key = monthly ? `${cursor.getFullYear()}-${cursor.getMonth()}` : dayKey(cursor)
    buckets.push({ date: new Date(cursor), amountMinor: totals.get(key) ?? 0 })
    if (monthly) cursor.setMonth(cursor.getMonth() + 1)
    else cursor.setDate(cursor.getDate() + 1)
  }
  return buckets
}

/** Year navigation over twelve months; picking one jumps the anchor there. */
function MonthGrid({ anchor, onPick }: { anchor: Date; onPick: (month: Date) => void }) {
  const [year, setYear] = useState(anchor.getFullYear())
  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center">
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
          const selected = year === anchor.getFullYear() && index === anchor.getMonth()
          return (
            <button
              key={index}
              type="button"
              aria-pressed={selected}
              onClick={() => onPick(new Date(year, index, 1))}
              className={cn(
                "min-h-[38px] rounded-[10px] text-[15px] transition-colors",
                selected ? "bg-brand font-bold text-black" : "bg-label/6 text-label hover:bg-label/10",
              )}
            >
              {index + 1}月
            </button>
          )
        })}
      </div>
    </div>
  )
}
