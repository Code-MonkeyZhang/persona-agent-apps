/** Form building blocks in the inset grouped style of the reference screens. */

import * as SwitchPrimitive from "@radix-ui/react-switch"
import type { ReactNode } from "react"
import { cn } from "@/lib/utils"

/** A titled group of rows on a rounded card, with an optional footnote. */
export function FormSection({ title, footer, children }: { title?: ReactNode; footer?: ReactNode; children: ReactNode }) {
  return (
    <section className="px-4 pb-6">
      {title && <h3 className="px-4 pb-2 text-[13px] text-label-secondary">{title}</h3>}
      <div className="overflow-hidden rounded-[16px] bg-card">{children}</div>
      {footer && <p className="px-4 pt-2 text-[13px] leading-snug text-label-secondary">{footer}</p>}
    </section>
  )
}

/** One row of a form: a fixed width caption on the left, the field on the right. */
export function FormRow({ label, children, className }: { label?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <div className={cn("flex min-h-11 items-center gap-3 px-4 [&+&]:border-t [&+&]:border-line", className)}>
      {label !== undefined && <span className="w-[54px] shrink-0">{label}</span>}
      <span className="flex min-w-0 flex-1 justify-end">{children}</span>
    </div>
  )
}

/** A right aligned text input, the look of the editor fields. It fills its row so the whole row is the target. */
export function FieldInput({ className, ...props }: React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      {...props}
      className={cn(
        "h-11 w-full min-w-0 bg-transparent text-right text-[17px] outline-none placeholder:text-label-secondary/60",
        className,
      )}
    />
  )
}

export function FieldTextarea({ className, ...props }: React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return (
    <textarea
      {...props}
      className={cn(
        "w-full min-w-0 resize-y bg-transparent py-2 text-[17px] leading-snug outline-none placeholder:text-label-secondary/60",
        className,
      )}
    />
  )
}

/** The segmented control above the editor form. */
export function Segmented<T extends string>({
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
    <div role="radiogroup" className={cn("flex rounded-[9px] bg-fill p-[2px]", className)}>
      {options.map((option) => {
        const selected = option.value === value
        return (
          <button
            key={option.value}
            type="button"
            role="radio"
            aria-checked={selected}
            onClick={() => onChange(option.value)}
            className={cn(
              "flex-1 rounded-[7px] py-[5px] text-[13px] transition-[background-color,box-shadow,color]",
              selected
                ? "bg-background font-semibold text-label shadow-[0_3px_8px_rgba(0,0,0,0.12),0_1px_1px_rgba(0,0,0,0.16)]"
                : "text-label",
            )}
          >
            {option.label}
          </button>
        )
      })}
    </div>
  )
}

/** A switch at the iOS size, 51 by 31 points with a 27 point thumb. */
export function IosSwitch({ checked, onCheckedChange, disabled, ariaLabel }: {
  checked: boolean
  onCheckedChange: (checked: boolean) => void
  disabled?: boolean
  ariaLabel: string
}) {
  return (
    <SwitchPrimitive.Root
      checked={checked}
      onCheckedChange={onCheckedChange}
      disabled={disabled}
      aria-label={ariaLabel}
      className={cn(
        "relative h-[31px] w-[51px] shrink-0 rounded-full border border-transparent outline-none transition-colors",
        "focus-visible:ring-2 focus-visible:ring-ring/50 disabled:opacity-50",
        checked ? "bg-income" : "bg-fill-2",
      )}
    >
      <SwitchPrimitive.Thumb
        className={cn(
          "block size-[27px] rounded-full bg-background shadow-[0_3px_8px_rgba(0,0,0,0.15),0_1px_1px_rgba(0,0,0,0.16)] transition-transform",
          checked ? "translate-x-[21px]" : "translate-x-[1px]",
        )}
      />
    </SwitchPrimitive.Root>
  )
}


