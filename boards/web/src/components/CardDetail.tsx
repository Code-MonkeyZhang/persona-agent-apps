/**
 * Everything about one card: its status, its fields as pills, its note and
 * what it points at. It sits in a dialog or a sheet, which is why it never
 * draws its own frame.
 */

import { useEffect, useState, type ReactNode } from "react"
import { ExternalLink, FileText, FolderOpen, Sparkles, X } from "lucide-react"
import { BarButton, Pill, PrimaryButton, TagChip } from "@/components/parts"
import { hasForm, metaLine, optionOf, safeUrl, shortCode } from "@/lib/present"
import type { Board, Card, CardInput, Field } from "@/lib/types"

/** The fields whose values carry a color of their own, which a selected pill shows. */
const COLORED = new Set(["type", "value"])

interface PillValue {
  value: string | null
  text: string
  /** Set when the value has a color of its own. */
  tint?: string
  ink?: string
  dashed?: boolean
}

type PillVariant = "gray" | "dark"

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex gap-3 pt-4">
      <span className="w-14 shrink-0 pt-2 text-[13px] leading-6 text-[#52525b]">{label}</span>
      <div className="flex min-w-0 flex-wrap gap-[7px]">{children}</div>
    </div>
  )
}

/** One row of pills. A tap picks a value, and the value on show cannot be picked again. */
function PillRow({
  label,
  values,
  current,
  disabled,
  onPick,
  plain = "dark",
}: {
  label: string
  values: PillValue[]
  current: string | null
  disabled: boolean
  onPick: (value: string | null) => Promise<unknown>
  /** How a selected value without a color of its own is drawn. */
  plain?: PillVariant
}) {
  return (
    <Row label={label}>
      {values.map((entry) => (
        <Pill
          key={entry.text}
          selected={current === entry.value}
          variant={entry.tint ? "tint" : plain}
          tint={entry.tint && entry.ink ? { tint: entry.tint, ink: entry.ink } : undefined}
          dashed={entry.dashed}
          disabled={disabled || current === entry.value}
          onClick={() => void onPick(entry.value).catch(() => undefined)}
        >
          {entry.text}
        </Pill>
      ))}
    </Row>
  )
}

/** The values of an enum field, with the unset one unless the field needs a value. */
function fieldPills(field: Field): PillValue[] {
  const colored = COLORED.has(field.key)
  const values: PillValue[] = field.options.map((option) => ({
    value: option.value,
    text: option.label,
    tint: colored ? option.tint : undefined,
    ink: colored ? option.ink : undefined,
  }))
  return field.required ? values : [...values, { value: null, text: field.noneLabel, dashed: true }]
}

const valueOf = (value: unknown): string | null => (typeof value === "string" && value ? value : null)

export function CardDetail({
  board,
  card,
  readOnly,
  onClose,
  onPatch,
  onEdit,
  onDelete,
  onOpenDraft,
  onOpenFolder,
}: {
  board: Board
  card: Card
  readOnly: boolean
  onClose: () => void
  onPatch: (input: CardInput) => Promise<unknown>
  onEdit: () => void
  onDelete: () => void
  onOpenDraft: () => void
  onOpenFolder: (kind: "transcripts" | "code") => void
}) {
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState("")

  // Another card or another opening always starts with the note as it is stored.
  useEffect(() => {
    setEditing(false)
  }, [card.board, card.id])

  const bodyField = board.fields.find((field) => field.key === "body")
  const url = safeUrl(card.fields.url)
  const link = valueOf(card.fields.link)
  const codeFolder = valueOf(card.fields.code)
  const target = valueOf(card.fields.target)
  const labels = Array.isArray(card.fields.labels) ? card.fields.labels.map(String) : []
  const colorField = board.fields.find((field) => field.key === board.colorField)
  const bar = colorField ? (optionOf(colorField, card.fields[colorField.key])?.color ?? "#d4d4d8") : null

  const saveNote = async () => {
    setEditing(false)
    if (draft === (card.body ?? "")) return
    try {
      await onPatch({ body: draft || null })
    } catch {
      // The notice of the panel already says what went wrong.
    }
  }

  const links = [
    link && board.key === "input" ? { text: "打开笔记 ↗", run: onOpenDraft } : null,
    hasForm(board) && !readOnly ? { text: "编辑", run: onEdit } : null,
    board.canDelete && !readOnly ? { text: "删除", run: onDelete, danger: true } : null,
  ].filter(Boolean) as { text: string; run: () => void; danger?: boolean }[]

  return (
    <div className="px-4 pt-1 pb-[max(env(safe-area-inset-bottom),16px)]">
      <div className="flex gap-2">
        <span className="tabular w-10 shrink-0 pt-[3px] text-[13px] leading-[22px] font-bold text-[#a6a6ae]">
          {shortCode(board, card)}
        </span>
        <h2 className="line-clamp-2 min-w-0 flex-1 text-[17px] leading-[22px] font-semibold text-label">{card.title}</h2>
        <button
          type="button"
          aria-label="关闭"
          onClick={onClose}
          className="flex size-8 shrink-0 items-center justify-center rounded-full bg-fill text-label-secondary transition-colors hover:bg-fill-2"
        >
          <X size={16} strokeWidth={2.4} aria-hidden />
        </button>
      </div>
      <p className="flex items-center gap-1.5 pl-12 text-[13px] text-label-secondary">
        {bar && <span aria-hidden className="size-2 shrink-0 rounded-full" style={{ background: bar }} />}
        <span className="truncate">{metaLine(board, card)}</span>
        {card.source === "agent" && <Sparkles size={12} aria-label="由 Agent 加入" className="shrink-0 text-brand" />}
      </p>

      <div>
        <PillRow
          label="状态"
          values={board.statuses.map((status) => ({ value: status.name, text: status.label }))}
          current={card.status}
          disabled={readOnly}
          onPick={(status) => onPatch({ status })}
          plain="gray"
        />
      </div>
      {board.fields
        .filter((field) => field.pill && field.editable)
        .map((field) => (
          <PillRow
            key={field.key}
            label={field.label}
            values={fieldPills(field)}
            current={valueOf(card.fields[field.key])}
            disabled={readOnly}
            onPick={(value) => onPatch({ [field.key]: value })}
          />
        ))}
      {labels.length > 0 && (
        <Row label="标签">
          {labels.map((label) => (
            <TagChip key={label} tag={{ text: label, tint: "#f1f1f4", ink: "#52525b" }} />
          ))}
        </Row>
      )}
      {board.key === "study" && target && (
        <div className="flex gap-3 pt-4">
          <span className="w-14 shrink-0 text-[13px] leading-6 text-[#52525b]">项目落点</span>
          <span className="min-w-0 flex-1 text-[15px] leading-6 break-words">{target}</span>
        </div>
      )}

      {bodyField && (
        <section className="pt-4">
          <div className="flex items-center justify-between">
            <h3 className="text-[13px] text-[#52525b]">{bodyField.label}</h3>
            {bodyField.editable && !readOnly && !editing && (
              <BarButton
                onClick={() => {
                  setDraft(card.body ?? "")
                  setEditing(true)
                }}
                className="-mr-2 font-semibold"
              >
                编辑
              </BarButton>
            )}
          </div>
          {editing ? (
            <div className="mt-2">
              <textarea
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                rows={4}
                autoFocus
                aria-label={bodyField.label}
                className="w-full resize-y rounded-[12px] bg-fill/60 p-3 text-[15px] leading-relaxed outline-none"
              />
              <div className="flex justify-end gap-1">
                <BarButton onClick={() => setEditing(false)}>取消</BarButton>
                <BarButton onClick={() => void saveNote()} className="font-semibold">
                  保存
                </BarButton>
              </div>
            </div>
          ) : (
            <div className="mt-2 rounded-[12px] bg-fill/60 p-3 text-[15px] leading-relaxed whitespace-pre-wrap break-words">
              {card.body || (
                <span className="text-label-tertiary">
                  {board.key === "input" ? "还没写。看完可以对 Agent 说两句，由它代写。" : `还没有${bodyField.label}。`}
                </span>
              )}
            </div>
          )}
        </section>
      )}

      <div className="flex flex-col gap-2 pt-5">
        {(board.key === "input" || board.key === "task") && url && (
          <a
            href={url}
            target="_blank"
            rel="noopener noreferrer"
            className="flex h-12 w-full items-center justify-center gap-1 rounded-[14px] bg-brand text-[17px] font-semibold text-white transition-colors hover:bg-brand-strong active:opacity-80"
          >
            {board.key === "input" ? "打开内容" : "在 GitHub 打开"}
            <ExternalLink size={16} aria-hidden />
          </a>
        )}
        {board.key === "output" && link && (
          <PrimaryButton onClick={onOpenDraft}>
            打开草稿
            <FileText size={16} aria-hidden />
          </PrimaryButton>
        )}
        {board.key === "study" && (
          <PrimaryButton onClick={() => onOpenFolder("transcripts")}>
            打开讲义目录
            <FolderOpen size={16} aria-hidden />
          </PrimaryButton>
        )}
        {board.key === "study" && codeFolder && (
          <PrimaryButton onClick={() => onOpenFolder("code")} className="bg-card text-label hover:bg-fill-2">
            打开代码目录
            <FolderOpen size={16} aria-hidden />
          </PrimaryButton>
        )}
      </div>

      {links.length > 0 ? (
        <div className="flex items-center justify-center gap-8 pt-4 pb-1 text-[15px] font-semibold">
          {links.map((link) => (
            <button key={link.text} type="button" onClick={link.run} className={link.danger ? "text-[#ff3b30]" : "text-label"}>
              {link.text}
            </button>
          ))}
        </div>
      ) : (
        <div className="h-3" />
      )}
    </div>
  )
}
