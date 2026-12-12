/** Every filter of a board on one sheet, each a row of single choice chips. */

import { BarButton, Pill, PrimaryButton } from "@/components/parts"
import { Sheet, type SheetVariant } from "@/components/Sheet"
import { UNSET } from "@/lib/present"
import type { Board } from "@/lib/types"

export function FilterSheet({
  open,
  onOpenChange,
  board,
  filters,
  onChange,
  variant,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  board: Board
  filters: Record<string, string | null>
  onChange: (filters: Record<string, string | null>) => void
  variant: SheetVariant
}) {
  const filterable = board.fields.filter((field) => field.filterable)
  const pick = (key: string, value: string | null) => onChange({ ...filters, [key]: value })

  return (
    <Sheet
      open={open}
      onOpenChange={onOpenChange}
      title="筛选"
      variant={variant}
      bodyClassName="px-4"
      trailing={
        <BarButton
          onClick={() => onChange(Object.fromEntries(filterable.map((field) => [field.key, null])))}
          className="font-semibold"
        >
          重置
        </BarButton>
      }
      footer={<PrimaryButton onClick={() => onOpenChange(false)}>完成</PrimaryButton>}
    >
      {filterable.map((field) => (
        <section key={field.key} className="pt-3 first:pt-1">
          <h3 className="pb-2 text-[13px] text-[#52525b]">{field.label}</h3>
          <div className="flex flex-wrap gap-[7px]">
            <Pill selected={filters[field.key] == null} onClick={() => pick(field.key, null)}>
              全部
            </Pill>
            {field.options.map((option) => (
              <Pill key={option.value} selected={filters[field.key] === option.value} onClick={() => pick(field.key, option.value)}>
                {option.label}
              </Pill>
            ))}
            {!field.required && (
              <Pill dashed selected={filters[field.key] === UNSET} onClick={() => pick(field.key, UNSET)}>
                {field.noneLabel}
              </Pill>
            )}
          </div>
        </section>
      ))}
      <div className="h-2" />
    </Sheet>
  )
}
