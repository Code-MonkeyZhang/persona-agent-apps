/**
 * A sheet from the bottom edge of a phone, or a centered dialog on a desktop
 * panel, plus the iOS style alert. The body of a sheet draws no scrollbar. Its
 * top and bottom edges fade the content that scrolls under them, which says
 * where more content waits.
 */

import type { ReactNode } from "react"
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog"
import { useScrollFade } from "@/hooks/useScrollFade"
import { cn } from "@/lib/utils"

export type SheetVariant = "sheet" | "dialog"

export function Sheet({
  open,
  onOpenChange,
  title,
  leading,
  trailing,
  children,
  footer,
  variant = "sheet",
  header = true,
  className,
  bodyClassName,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  /** Read out to assistive technology even when no header shows it. */
  title: string
  /** A sheet whose content carries its own headline leaves the bar out. */
  header?: boolean
  leading?: ReactNode
  trailing?: ReactNode
  children: ReactNode
  /** Pinned content under the scrollable body, such as a primary action. */
  footer?: ReactNode
  className?: string
  bodyClassName?: string
  variant?: SheetVariant
}) {
  // The dialog content is mounted only while it is open, so the body arrives after the first render and the ref has to be a callback.
  const { scrollRef, maskImage } = useScrollFade()

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        showCloseButton={false}
        aria-describedby={undefined}
        onOpenAutoFocus={(event) => {
          // A sheet opened from a menu item would otherwise light up its first button with a focus ring.
          event.preventDefault()
          ;(event.target as HTMLElement).focus()
        }}
        className={cn(
          "flex max-h-[92dvh] flex-col gap-0 overflow-hidden border-line bg-page p-0 shadow-2xl",
          variant === "sheet"
            ? "inset-x-0 top-auto bottom-0 max-w-none translate-x-0 translate-y-0 rounded-t-[20px] rounded-b-none border-x-0 border-b-0 sm:max-w-none data-[state=open]:animate-sheet-in data-[state=closed]:animate-sheet-out"
            : "left-1/2 top-1/2 w-[calc(100%-48px)] max-w-[720px] rounded-[20px] sm:max-w-[720px] data-[state=open]:animate-pop-in data-[state=closed]:animate-pop-out",
          className,
        )}
      >
        <DialogTitle className="sr-only">{title}</DialogTitle>
        {header && (
          // The two sides share the room equally, so a long title shrinks in the middle instead of pushing a button off.
          <div className="flex h-11 w-full shrink-0 items-center px-2">
            <div className="flex min-w-0 flex-1 items-center">{leading}</div>
            <div className="min-w-0 truncate px-2 text-[17px] font-semibold">{title}</div>
            <div className="flex min-w-0 flex-1 items-center justify-end">{trailing}</div>
          </div>
        )}
        {/* The content sits in one box, which is what the fade watches for a change of height. */}
        <div
          ref={scrollRef}
          className={cn("no-scrollbar mx-auto min-h-0 w-full flex-1 overflow-y-auto overscroll-contain", bodyClassName)}
          style={{ maskImage, WebkitMaskImage: maskImage }}
        >
          <div>{children}</div>
        </div>
        {footer && <div className="shrink-0 px-4 pt-2 pb-[max(env(safe-area-inset-bottom),16px)]">{footer}</div>}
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
                action.destructive ? "text-[#ff3b30]" : "text-brand",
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
