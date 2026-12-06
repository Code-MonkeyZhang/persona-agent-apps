/** Small visual parts shared by the three tabs, ported from the reference design system. */

import type { ComponentProps, ReactNode } from "react"
import type { LucideIcon } from "lucide-react"
import NumberFlow from "@number-flow/react"
import { currency, formatted } from "@/lib/format"
import { hexColor, iconForSymbol } from "@/lib/sfSymbols"
import type { Category, Kind } from "@/lib/types"
import { cn } from "@/lib/utils"

/**
 * A grouped amount that rolls from its previous value to the new one whenever
 * the data behind it changes. With yuan it always shows two decimals and the
 * currency sign, otherwise it drops decimals that are zero.
 */
export function RollingAmount({ minor, yuan = false, className }: { minor: number; yuan?: boolean; className?: string }) {
  return (
    <NumberFlow
      locales="zh-CN"
      value={minor / 100}
      format={{ minimumFractionDigits: yuan || minor % 100 !== 0 ? 2 : 0, maximumFractionDigits: 2 }}
      prefix={yuan ? "¥" : undefined}
      className={cn("tabular", className)}
    />
  )
}

/** A circular icon tile in the category color, 44pt by default like the reference. */
export function CategoryBadge({ category, size = 44 }: { category?: Category | null; size?: number }) {
  const Icon = iconForSymbol(category?.symbolName)
  return (
    <span
      role="img"
      aria-label={category?.name ?? "未知分类"}
      className="inline-flex shrink-0 items-center justify-center rounded-full bg-icon-bg"
      style={{ width: size, height: size, color: hexColor(category?.colorHex) }}
    >
      <Icon aria-hidden size={size * 0.42} strokeWidth={2} />
    </span>
  )
}

/** A white rounded surface with the reference app's 20pt radius and 16pt padding. */
export function LedgerCard({ className, children }: { className?: string; children: ReactNode }) {
  return <div className={cn("min-w-0 rounded-[20px] bg-card p-4", className)}>{children}</div>
}

/** Icon, headline and one line of explanation, used whenever a list would be empty. */
export function EmptyLedgerState({
  icon: Icon,
  title,
  message,
}: {
  icon: LucideIcon
  title: string
  message: string
}) {
  return (
    <div className="flex flex-col items-center gap-3 py-11 text-center">
      <Icon aria-hidden size={42} strokeWidth={1} className="text-brand" />
      <div className="text-[17px] font-semibold">{title}</div>
      <div className="max-w-[28ch] text-[15px] text-label-secondary">{message}</div>
    </div>
  )
}

/** A capsule with one segment per period, the selected one filled with the label color. */
export function PeriodSegment<T extends string>({
  value,
  onChange,
  options,
  className,
}: {
  value: T
  onChange: (value: T) => void
  options: readonly { value: T; label: string }[]
  className?: string
}) {
  return (
    <div role="tablist" className={cn("flex gap-[3px] rounded-full border border-label/50 p-1", className)}>
      {options.map((option) => {
        const selected = option.value === value
        return (
          <button
            key={option.value}
            type="button"
            role="tab"
            aria-selected={selected}
            onClick={() => onChange(option.value)}
            className={cn(
              "flex-1 rounded-full py-2 text-[15px] transition-colors",
              selected ? "bg-label font-semibold text-background" : "text-label",
            )}
          >
            {option.label}
          </button>
        )
      })}
    </div>
  )
}

/** The signed amount of an entry, red for expenses and green for income. */
export function AmountLabel({ minor, kind, className }: { minor: number; kind: Kind; className?: string }) {
  return (
    <span
      aria-label={`${kind === "expense" ? "支出" : "收入"}${currency(minor)}`}
      className={cn("text-[17px] font-semibold tabular", kind === "expense" ? "text-expense" : "text-income", className)}
    >
      {formatted(minor, kind)}
    </span>
  )
}

/** A plain round icon button in the tint color, the toolbar item of the reference app. */
export function IconButton({ label, className, children, ...props }: ComponentProps<"button"> & { label: string }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      {...props}
      className={cn(
        "flex size-9 shrink-0 items-center justify-center rounded-full text-brand transition-colors",
        "hover:bg-label/5 active:bg-label/10 disabled:opacity-35",
        className,
      )}
    >
      {children}
    </button>
  )
}

/** A text button that fills the height of the bar it sits in, like an iOS bar button. */
export function BarButton({ className, children, ...props }: ComponentProps<"button">) {
  return (
    <button
      type="button"
      {...props}
      className={cn("flex h-11 shrink-0 items-center px-2 text-[17px] text-brand transition-opacity active:opacity-60 disabled:opacity-40", className)}
    >
      {children}
    </button>
  )
}

/** The 44pt bar at the top of a sheet or a pushed page, with a centered title. */
export function NavBar({
  title,
  leading,
  trailing,
  backLabel,
  onBack,
  className,
}: {
  title: string
  leading?: ReactNode
  trailing?: ReactNode
  backLabel?: string
  onBack?: () => void
  className?: string
}) {
  return (
    <div className={cn("grid h-11 shrink-0 grid-cols-[1fr_auto_1fr] items-center px-2", className)}>
      <div className="flex items-center">
        {onBack && (
          <IconButton
            label={backLabel ? `返回${backLabel}` : "返回"}
            onClick={onBack}
            className={cn("-ml-1", backLabel && "w-auto justify-start gap-0.5 pr-3 pl-2")}
          >
            <svg width="13" height="21" viewBox="0 0 13 21" fill="none" aria-hidden>
              <path
                d="M11 2L3 10.5L11 19"
                stroke="currentColor"
                strokeWidth="2.4"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
            {backLabel && <span className="max-w-[96px] truncate text-[17px]">{backLabel}</span>}
          </IconButton>
        )}
        {leading}
      </div>
      <div className="truncate px-2 text-[17px] font-semibold">{title}</div>
      <div className="flex items-center justify-end">{trailing}</div>
    </div>
  )
}
