/**
 * The form that adds a card or changes what pills cannot: the title, links,
 * numbers and the note. Enum fields are picked with the same pills the detail
 * uses, and on a new study section the course is picked the same way.
 */

import { useEffect, useState, type InputHTMLAttributes } from "react"
import { ApiError } from "@/lib/api"
import { shortCode } from "@/lib/present"
import type { Board, Card, CardInput, Field } from "@/lib/types"
import { BarButton, Pill } from "@/components/parts"
import { IosAlert, Sheet, type SheetVariant } from "@/components/Sheet"
import { cn } from "@/lib/utils"

const asText = (value: unknown): string => (typeof value === "string" ? value : typeof value === "number" ? String(value) : "")

function Caption({ children }: { children: string }) {
  return <h3 className="pb-2 text-[13px] text-[#52525b]">{children}</h3>
}

function FieldInput({ label, className, ...props }: InputHTMLAttributes<HTMLInputElement> & { label: string }) {
  return (
    <input
      {...props}
      aria-label={label}
      className={cn(
        "h-11 w-full min-w-0 rounded-[10px] bg-fill/60 px-3 text-[15px] outline-none placeholder:text-label-tertiary",
        className,
      )}
    />
  )
}

export function CardForm({
  open,
  onOpenChange,
  board,
  card,
  variant,
  onSave,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  board: Board
  /** Null adds a card, anything else changes this one. */
  card: Card | null
  variant: SheetVariant
  onSave: (input: CardInput) => Promise<void>
}) {
  const [title, setTitle] = useState("")
  const [picks, setPicks] = useState<Record<string, string | null>>({})
  const [text, setText] = useState<Record<string, string>>({})
  const [optional, setOptional] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const editable = board.fields.filter((field) => field.editable)
  const enums = editable.filter((field) => field.kind === "enum")
  // The course of a section is chosen once, when the section is added.
  const course = card === null ? board.fields.find((field) => field.key === "course") : undefined
  const inputs = editable.filter((field) => field.kind === "text" || field.kind === "path" || field.kind === "url")
  const numbers = editable.filter((field) => field.kind === "number")
  const flag = editable.find((field) => field.kind === "flag")
  const note = editable.find((field) => field.key === "body")

  // Every opening starts from the card being changed, or from everything unset.
  useEffect(() => {
    if (!open) return
    setTitle(card?.title ?? "")
    setPicks(Object.fromEntries(enums.map((field) => [field.key, asText(card?.fields[field.key]) || null])))
    setText(Object.fromEntries(inputs.map((field) => [field.key, asText(card?.fields[field.key])])))
    setOptional(Boolean(card?.fields.optional))
    setError(null)
  }, [open, card, board])

  const pick = (field: Field, value: string | null) => setPicks((previous) => ({ ...previous, [field.key]: value }))

  const save = async () => {
    if (!title.trim()) {
      setError("请输入标题")
      return
    }
    if (course && !picks.course) {
      setError(`请选择${course.label}`)
      return
    }
    const input: CardInput = { title: title.trim() }
    for (const field of [...enums, ...(course ? [course] : [])]) input[field.key] = picks[field.key] ?? null
    for (const field of inputs) input[field.key] = text[field.key]?.trim() || null
    for (const field of numbers) {
      const raw = text[field.key]?.trim()
      if (!raw) {
        input[field.key] = null
        continue
      }
      const value = Number(raw)
      if (!Number.isInteger(value) || value < 0) {
        setError(`${field.label}要是一个非负整数`)
        return
      }
      input[field.key] = value
    }
    if (flag) input[flag.key] = optional
    if (note) input[note.key] = text[note.key] ?? null
    try {
      await onSave(input)
      onOpenChange(false)
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : String(caught))
    }
  }

  return (
    <>
      <Sheet
        open={open}
        onOpenChange={onOpenChange}
        title={card ? "编辑" : "新增卡片"}
        variant={variant}
        bodyClassName="px-4"
        leading={<BarButton onClick={() => onOpenChange(false)}>取消</BarButton>}
        trailing={
          <BarButton onClick={() => void save()} className="font-semibold">
            保存
          </BarButton>
        }
      >
        <section className={cn("pt-1", card && "flex gap-2")}>
          {card && (
            <span className="tabular w-10 shrink-0 pt-3 text-[13px] font-bold text-[#a6a6ae]">{shortCode(board, card)}</span>
          )}
          <FieldInput
            label="标题"
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            placeholder="这张卡片叫什么"
            className={card ? "flex-1" : undefined}
          />
        </section>

        {[...(course ? [course] : []), ...enums].map((field) => (
          <section key={field.key} className="pt-5">
            <Caption>{field.label}</Caption>
            <div className="flex flex-wrap gap-[7px]">
              {!field.required && (
                <Pill selected={!picks[field.key]} dashed onClick={() => pick(field, null)}>
                  {field.noneLabel}
                </Pill>
              )}
              {field.options.map((option) => (
                <Pill key={option.value} selected={picks[field.key] === option.value} onClick={() => pick(field, option.value)}>
                  {option.label}
                </Pill>
              ))}
            </div>
          </section>
        ))}

        {inputs.map((field) => (
          <section key={field.key} className="pt-5">
            <Caption>{field.label}</Caption>
            <FieldInput
              label={field.label}
              value={text[field.key] ?? ""}
              onChange={(event) => setText((previous) => ({ ...previous, [field.key]: event.target.value }))}
              placeholder={field.kind === "url" ? "https://" : field.kind === "path" ? "本地文件路径" : "可选"}
              inputMode={field.kind === "url" ? "url" : undefined}
              autoCapitalize="off"
              autoCorrect="off"
              spellCheck={false}
            />
          </section>
        ))}

        {numbers.length > 0 && (
          <section className="pt-5">
            <div className="grid grid-cols-2 gap-3">
              {numbers.map((field) => (
                <label key={field.key} className="flex flex-col gap-2">
                  <span className="text-[13px] text-[#52525b]">{field.label}</span>
                  <FieldInput
                    label={field.label}
                    inputMode="numeric"
                    value={text[field.key] ?? ""}
                    onChange={(event) => setText((previous) => ({ ...previous, [field.key]: event.target.value }))}
                    placeholder={field.key === "minutes" ? "分钟" : undefined}
                  />
                </label>
              ))}
            </div>
          </section>
        )}

        {flag && (
          <section className="pt-5">
            <Caption>{flag.label}</Caption>
            <div className="flex gap-[7px]">
              <Pill selected={!optional} onClick={() => setOptional(false)}>
                否
              </Pill>
              <Pill selected={optional} onClick={() => setOptional(true)}>
                是
              </Pill>
            </div>
          </section>
        )}

        {note && (
          <section className="pt-5">
            <Caption>{note.label}</Caption>
            <textarea
              value={text[note.key] ?? ""}
              onChange={(event) => setText((previous) => ({ ...previous, [note.key]: event.target.value }))}
              rows={3}
              aria-label={note.label}
              placeholder="可选"
              className="w-full resize-y rounded-[10px] bg-fill/60 p-3 text-[15px] leading-relaxed outline-none placeholder:text-label-tertiary"
            />
          </section>
        )}
        <div className="h-2" />
      </Sheet>

      <IosAlert open={error !== null} onOpenChange={() => setError(null)} title="无法保存" message={error ?? ""} actions={[{ label: "知道了", cancel: true }]} />
    </>
  )
}
