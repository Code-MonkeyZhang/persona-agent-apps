/** Small visual parts shared by the four boards. */

import type { ComponentProps, ReactNode } from "react"
import type { LucideIcon } from "lucide-react"
import type { Tag } from "@/lib/present"
import { cn } from "@/lib/utils"

/** A plain round icon button in the tint color. */
export function IconButton({ label, className, children, ...props }: ComponentProps<"button"> & { label: string }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      {...props}
      className={cn(
        "flex size-9 shrink-0 items-center justify-center rounded-full text-brand transition-colors",
        "hover:bg-fill-2 active:bg-fill disabled:opacity-35",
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
      className={cn(
        "flex h-11 shrink-0 items-center px-2 text-[17px] text-brand transition-opacity active:opacity-60 disabled:opacity-40",
        className,
      )}
    >
      {children}
    </button>
  )
}

type PillVariant = "gray" | "dark" | "tint"

/** One value of a field in the detail. A tap picks it. */
export function Pill({
  selected,
  variant = "dark",
  tint,
  dashed,
  onClick,
  disabled,
  children,
}: {
  selected: boolean
  /** gray is for a status, dark for a plain choice, tint for a value with a color of its own. */
  variant?: PillVariant
  tint?: { tint: string; ink: string }
  dashed?: boolean
  onClick?: () => void
  disabled?: boolean
  children: ReactNode
}) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      disabled={disabled}
      onClick={onClick}
      style={selected && variant === "tint" && tint ? { background: tint.tint, color: tint.ink } : undefined}
      className={cn(
        "flex h-9 shrink-0 items-center justify-center rounded-full border px-3 text-[15px] font-semibold whitespace-nowrap transition-colors",
        // The value on show cannot be picked again, but it must not look out of reach.
        !selected && "disabled:opacity-50",
        // An unset value stays an outline even while it is the one on show.
        selected && dashed && "border-dashed border-label bg-card text-label",
        selected && !dashed && variant === "gray" && "border-transparent bg-[#e4e4e7] text-label",
        selected && !dashed && variant === "dark" && "border-label bg-label text-card",
        selected && !dashed && variant === "tint" && "border-transparent",
        !selected && "border-line-strong bg-card text-label hover:bg-fill-2",
        !selected && dashed && "border-dashed border-[#c4c4ca] text-label-tertiary",
      )}
    >
      {children}
    </button>
  )
}

/** A tag on a card: colored, outlined, or dashed when the value is not set. */
export function TagChip({ tag, className }: { tag: Tag; className?: string }) {
  if (tag.dashed) {
    return (
      <span className={cn("flex h-[22px] shrink-0 items-center rounded-[6px] border border-dashed border-[#c4c4ca] px-[7px] text-[11px] font-bold whitespace-nowrap text-label-tertiary", className)}>
        {tag.text}
      </span>
    )
  }
  if (tag.outline) {
    return (
      <span className={cn("flex h-[22px] shrink-0 items-center rounded-[6px] border border-[#d4d4d8] bg-card px-[6px] text-[11px] font-bold whitespace-nowrap text-[#3f3f46]", className)}>
        {tag.text}
      </span>
    )
  }
  return (
    <span
      style={{ background: tag.tint, color: tag.ink }}
      className={cn("flex h-[22px] shrink-0 items-center rounded-[6px] px-[7px] text-[11px] font-bold whitespace-nowrap", className)}
    >
      {tag.text}
    </span>
  )
}

/** An icon, a headline and one line of explanation, used whenever a list is empty. */
export function EmptyState({
  icon: Icon,
  title,
  message,
  action,
  onAction,
}: {
  icon: LucideIcon
  title: string
  message: ReactNode
  action?: string
  onAction?: () => void
}) {
  return (
    <div className="flex flex-col items-center gap-3 px-6 py-16 text-center">
      <span className="flex size-16 items-center justify-center rounded-full bg-card">
        <Icon aria-hidden size={30} strokeWidth={1.4} className="text-label-secondary" />
      </span>
      <div className="text-[17px] font-semibold">{title}</div>
      <div className="max-w-[30ch] text-[14px] leading-snug text-label-secondary">{message}</div>
      {action && (
        <button
          type="button"
          onClick={onAction}
          className="mt-1 h-10 rounded-[10px] bg-card px-4 text-[15px] font-semibold text-label shadow-[0_1px_3px_rgba(0,0,0,0.1)] transition-colors hover:bg-fill-2"
        >
          {action}
        </button>
      )}
    </div>
  )
}

/** A strip above the board that says how things stand, with the actions it offers. */
export function Banner({
  tone = "warning",
  icon,
  actions = [],
  children,
}: {
  tone?: "warning" | "danger"
  icon?: ReactNode
  actions?: { label: string; run: () => void }[]
  children: ReactNode
}) {
  return (
    <div
      role="status"
      className={cn(
        "flex min-h-8 items-center gap-2 rounded-[10px] border px-3 py-1.5 text-[12px] font-semibold",
        tone === "warning" ? "border-warning-line bg-warning text-warning-ink" : "border-red/30 bg-red/10 text-[#b91c1c]",
      )}
    >
      {icon}
      <span className="min-w-0 flex-1">{children}</span>
      {actions.map((action) => (
        <button key={action.label} type="button" onClick={action.run} className="shrink-0 underline underline-offset-2">
          {action.label}
        </button>
      ))}
    </div>
  )
}

/** The full width filled button that closes a sheet or opens what a card points at. */
export function PrimaryButton({ className, children, ...props }: ComponentProps<"button">) {
  return (
    <button
      type="button"
      {...props}
      className={cn(
        "flex h-12 w-full items-center justify-center gap-1 rounded-[14px] bg-brand text-[17px] font-semibold text-white transition-colors",
        "hover:bg-brand-strong active:opacity-80 disabled:opacity-50",
        className,
      )}
    >
      {children}
    </button>
  )
}
