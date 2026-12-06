/** Bottom sheet on phones, centered dialog on wider panels, plus the iOS style alert. */

import type { ReactNode } from "react"
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog"
import { cn } from "@/lib/utils"

export interface SheetProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  title: string
  leading?: ReactNode
  trailing?: ReactNode
  children: ReactNode
  /** Pinned content under the scrollable body, such as a primary action. */
  footer?: ReactNode
  className?: string
  bodyClassName?: string
}

export function Sheet({ open, onOpenChange, title, leading, trailing, children, footer, className, bodyClassName }: SheetProps) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        showCloseButton={false}
        aria-describedby={undefined}
        onOpenAutoFocus={(event) => {
          // A sheet opened from a menu item would otherwise light up its first button with a focus ring.
          event.preventDefault()
          const sheet = event.target as HTMLElement
          sheet.focus()
        }}
        className={cn(
          "flex max-h-[92dvh] flex-col gap-0 overflow-hidden border-border bg-page p-0 shadow-2xl",
          "max-sm:inset-x-0 max-sm:top-auto max-sm:bottom-0 max-sm:max-w-none max-sm:translate-x-0 max-sm:translate-y-0 max-sm:rounded-t-[20px] max-sm:rounded-b-none max-sm:border-x-0 max-sm:border-b-0",
          "max-sm:data-[state=open]:animate-sheet-in max-sm:data-[state=closed]:animate-sheet-out",
          "sm:max-w-[560px] sm:rounded-[20px]",
          "sm:data-[state=open]:animate-pop-in sm:data-[state=closed]:animate-pop-out",
          className,
        )}
      >
        <DialogTitle className="sr-only">{title}</DialogTitle>
        <div className="mx-auto grid h-11 w-full max-w-[760px] shrink-0 grid-cols-[1fr_auto_1fr] items-center px-2">
          <div className="flex items-center">{leading}</div>
          <div className="truncate px-2 text-[17px] font-semibold">{title}</div>
          <div className="flex items-center justify-end">{trailing}</div>
        </div>
        <div className={cn("mx-auto min-h-0 w-full max-w-[760px] flex-1 overflow-y-auto overscroll-contain", bodyClassName)}>
          {children}
        </div>
        {footer && <div className="mx-auto w-full max-w-[760px] shrink-0 pb-[max(env(safe-area-inset-bottom),12px)]">{footer}</div>}
      </DialogContent>
    </Dialog>
  )
}

export interface AlertAction {
  label: string
  destructive?: boolean
  /** The cancel button is rendered in regular weight, as on iOS. */
  cancel?: boolean
  onClick?: () => void
}

/** A centered alert with stacked full width buttons separated by hairlines. */
export function IosAlert({
  open,
  onOpenChange,
  title,
  message,
  actions,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  title: string
  message?: ReactNode
  actions: AlertAction[]
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        showCloseButton={false}
        aria-describedby={undefined}
        className={cn(
          "w-[270px] max-w-[270px] gap-0 overflow-hidden rounded-[14px] p-0 text-center backdrop-blur-xl",
          "data-[state=open]:animate-pop-in data-[state=closed]:animate-pop-out",
        )}
      >
        <DialogTitle className="px-4 pt-5 text-center text-[17px] leading-snug font-semibold">{title}</DialogTitle>
        {message && (
          <DialogDescription className="px-4 pt-1 pb-4 text-center text-[13px] leading-snug text-label-secondary">
            {message}
          </DialogDescription>
        )}
        <div className="border-t border-line">
          {actions.map((action, index) => (
            <button
              key={action.label}
              type="button"
              onClick={() => {
                onOpenChange(false)
                action.onClick?.()
              }}
              className={cn(
                "block min-h-11 w-full px-3 py-[11px] text-[17px]",
                action.destructive ? "text-ios-red" : "text-brand",
                !action.cancel && "font-semibold",
                index > 0 && "border-t border-line",
              )}
            >
              {action.label}
            </button>
          ))}
        </div>
      </DialogContent>
    </Dialog>
  )
}
