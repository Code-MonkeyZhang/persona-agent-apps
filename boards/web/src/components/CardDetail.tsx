/**
 * Everything about one card, in two columns: a label on the left and its
 * value on the right, with every value starting at the same edge. The
 * title, the link, the note path and the note are changed in place. It sits
 * in a dialog or a sheet, which is why it never draws its own frame. The
 * way into what the card stands for is a round button at the top right,
 * next to the close button, so that it is reached without scrolling.
 */

import { useEffect, useState, type ComponentProps, type KeyboardEvent, type ReactNode } from "react"
import { ExternalLink, FileText, FolderOpen, Pencil, RefreshCw, Sparkles, X } from "lucide-react"
import { BarButton, Pill, TagChip } from "@/components/parts"
import { metaLine, needsForm, optionOf, safeUrl, shortCode } from "@/lib/present"
import { cn } from "@/lib/utils"
import type { Board, Card, CardInput, Field } from "@/lib/types"

/** The fields whose values carry a color of their own, which a selected pill shows. */
const COLORED = new Set(["type", "value"])

/**
 * The label column and the gap after it. The column is wide enough for the
 * longest label of the four boards, and every value starts where it ends.
 */
const LABEL = "w-[68px] shrink-0 text-[13px] leading-9 text-[#52525b]"
const COLUMN = "gap-2"
const VALUE_START = 76

/** The round button of the way into a card, at the top right in the tint of the title's pencil. */
const WAY_IN = "flex size-8 shrink-0 items-center justify-center rounded-full bg-brand-soft text-brand transition-colors hover:bg-brand/20 active:opacity-70"

interface PillValue {
  value: string | null
  text: string
  /** Set when the value has a color of its own. */
  tint?: string
  ink?: string
  dashed?: boolean
}

/** What is being changed in place: the title of the card or a key of it. */
type Editing = "title" | "url" | "link" | "body"

const valueOf = (value: unknown): string | null => (typeof value === "string" && value ? value : null)

/** A label on the left and its value on the right. Every value starts at the same edge. */
function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className={`flex ${COLUMN}`}>
      <span className={LABEL}>{label}</span>
      <div className="min-w-0 flex-1">{children}</div>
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
  plain?: "gray" | "dark"
}) {
  return (
    <Row label={label}>
      <div className="flex flex-wrap gap-1.5">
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
      </div>
    </Row>
  )
}

/** 取消 and 保存 under the value that is being changed, on the right edge of the value column. */
function EditActions({ onCancel, onSave, saveDisabled }: { onCancel: () => void; onSave: () => void; saveDisabled: boolean }) {
  return (
    <div className="flex h-9 items-center justify-end gap-1">
      <BarButton onClick={onCancel} className="h-9 px-3 text-[15px]">
        取消
      </BarButton>
      <BarButton onClick={onSave} disabled={saveDisabled} className="h-9 px-3 text-[15px] font-semibold">
        保存
      </BarButton>
    </div>
  )
}

/** A small tinted button next to a value, like reading the title of a link. */
function SoftButton({ className, children, ...props }: ComponentProps<"button">) {
  return (
    <button
      type="button"
      {...props}
      className={cn(
        "flex h-7 shrink-0 items-center gap-1 rounded-lg bg-brand-soft px-2.5 text-[13px] font-semibold text-brand-ink transition-colors",
        "hover:bg-brand/20 active:opacity-70 disabled:opacity-50",
        className,
      )}
    >
      {children}
    </button>
  )
}

/** The link or the path of a card in a box. A tap starts changing it, unless nothing can be changed. */
function ValueBox({ field, value, disabled, onEdit }: { field: Field; value: string | null; disabled: boolean; onEdit?: () => void }) {
  // A link is shown as it is typed, without the scheme and the www every link starts with.
  const shown = field.kind === "url" ? (value?.replace(/^(?:https?:\/\/)?(?:www\.)?/, "") || null) : value
  const content = (
    <>
      <span
        title={value ?? undefined}
        className={cn("min-w-0 flex-1 truncate text-left", field.kind === "url" ? "text-[13px]" : "text-[14px]", !shown && "text-label-tertiary")}
      >
        {shown || "未设置"}
      </span>
      {!disabled && <Pencil size={14} aria-hidden className="shrink-0 text-brand" />}
    </>
  )
  const frame = "flex h-9 w-full min-w-0 items-center gap-2 rounded-[10px] bg-fill/60 px-3"
  return disabled ? (
    <div className={frame}>{content}</div>
  ) : (
    <button
      type="button"
      onClick={onEdit}
      aria-label={`修改${field.label}`}
      className={cn(frame, "transition-colors hover:bg-fill-2 active:opacity-70")}
    >
      {content}
    </button>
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

export function CardDetail({
  board,
  card,
  readOnly,
  onClose,
  onPatch,
  onFetchTitle,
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
  onFetchTitle: () => Promise<unknown>
  onEdit: () => void
  onDelete: () => void
  onOpenDraft: () => void
  onOpenFolder: (kind: "transcripts" | "code") => void
}) {
  const [editing, setEditing] = useState<Editing | null>(null)
  const [draft, setDraft] = useState("")
  const [fetching, setFetching] = useState(false)

  // Another card or another opening always starts with every value as it is stored.
  useEffect(() => {
    setEditing(null)
    setFetching(false)
  }, [card.board, card.id])

  const bodyField = board.fields.find((field) => field.key === "body")
  const urlField = board.fields.find((field) => field.key === "url")
  const linkField = board.fields.find((field) => field.key === "link")
  const codeField = board.fields.find((field) => field.key === "code")
  const url = safeUrl(card.fields.url)
  const link = valueOf(card.fields.link)
  const codeFolder = valueOf(card.fields.code)
  const target = valueOf(card.fields.target)
  const labels = Array.isArray(card.fields.labels) ? card.fields.labels.map(String) : []
  const colorField = board.fields.find((field) => field.key === board.colorField)
  const bar = colorField ? (optionOf(colorField, card.fields[colorField.key])?.color ?? "#d4d4d8") : null
  const titleEditable = !board.external && !readOnly
  const emptyNote = board.key === "input" ? "还没写。看完可以对 Agent 说两句，由它代写。" : `还没有${bodyField?.label ?? "备注"}。`

  /**
   * The way into what the card stands for. The input and the task boards
   * open a link, the output board opens the draft of the card and the study
   * board opens the folder of its lectures.
   */
  const wayIn =
    (board.key === "input" || board.key === "task") && url
      ? { href: url, label: board.key === "input" ? "打开内容" : "在 GitHub 打开", Icon: ExternalLink }
      : board.key === "output" && link
        ? { run: onOpenDraft, label: "打开草稿", Icon: FileText }
        : board.key === "study"
          ? { run: () => onOpenFolder("transcripts"), label: "打开讲义目录", Icon: FolderOpen }
          : null

  /** The value of the card as it is stored, which is what a draft starts from. */
  const stored = (key: Editing) => (key === "title" ? card.title : key === "body" ? (card.body ?? "") : String(card.fields[key] ?? ""))
  const start = (key: Editing) => {
    setDraft(stored(key))
    setEditing(key)
  }
  const cancel = () => setEditing(null)

  const save = async () => {
    if (!editing) return
    const key = editing
    const value = draft.trim()
    setEditing(null)
    // The title stays as it is when nothing is typed, because the server wants one.
    if (key === "title" && !value) return
    if (value === stored(key).trim()) return
    try {
      await onPatch(key === "title" ? { title: value } : { [key]: value || null })
    } catch {
      // The notice of the store already says what went wrong.
    }
  }

  const grabTitle = async () => {
    setFetching(true)
    try {
      await onFetchTitle()
    } catch {
      // The notice of the store already says what went wrong.
    } finally {
      setFetching(false)
    }
  }

  const onKey = (event: KeyboardEvent<HTMLInputElement | HTMLTextAreaElement>) => {
    if (event.key === "Escape") cancel()
    // Enter saves a single line. In the note it makes a new line, so Cmd or Ctrl with Enter saves there.
    if (event.key === "Enter" && (editing !== "body" || event.metaKey || event.ctrlKey)) {
      event.preventDefault()
      void save()
    }
  }

  const lineInput = (field: Field) => (
    <>
      <input
        value={draft}
        onChange={(event) => setDraft(event.target.value)}
        onKeyDown={onKey}
        autoFocus
        autoCapitalize="off"
        autoCorrect="off"
        spellCheck={false}
        aria-label={field.label}
        inputMode={field.kind === "url" ? "url" : undefined}
        placeholder={field.kind === "url" ? "https://" : "本地文件路径"}
        className="h-9 w-full min-w-0 rounded-[10px] bg-fill/60 px-3 text-[15px] outline-none placeholder:text-label-tertiary"
      />
      <EditActions onCancel={cancel} onSave={() => void save()} saveDisabled={!draft.trim()} />
    </>
  )

  const links = [
    needsForm(board) && !readOnly ? { text: "编辑", run: onEdit } : null,
    board.canDelete && !readOnly ? { text: "删除", run: onDelete, danger: true } : null,
  ].filter(Boolean) as { text: string; run: () => void; danger?: boolean }[]

  return (
    <div className="px-4 pt-4 pb-[max(env(safe-area-inset-bottom),16px)]">
      <div className={`flex ${COLUMN}`}>
        <span className="tabular w-[68px] shrink-0 text-[13px] leading-8 font-bold text-[#a6a6ae]">{shortCode(board, card)}</span>
        {editing === "title" ? (
          <input
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={onKey}
            autoFocus
            aria-label="标题"
            placeholder="这张卡片叫什么"
            className="h-9 w-full min-w-0 flex-1 rounded-[10px] bg-fill/60 px-3 text-[15px] outline-none placeholder:text-label-tertiary"
          />
        ) : (
          <h2 className="min-w-0 flex-1 py-[5px] text-[17px] leading-[22px] font-semibold text-label">
            {titleEditable ? (
              <button type="button" onClick={() => start("title")} aria-label="修改标题" className="flex w-full min-w-0 items-start gap-1 text-left">
                <span className="line-clamp-2 min-w-0 flex-1">{card.title}</span>
                {/* The circle is taller than a line, so it reaches into the padding of the heading to sit level with the code. */}
                <span aria-hidden className="-my-[5px] flex size-8 shrink-0 items-center justify-center rounded-full bg-brand-soft text-brand">
                  <Pencil size={14} />
                </span>
              </button>
            ) : (
              <span className="line-clamp-2">{card.title}</span>
            )}
          </h2>
        )}
        {wayIn &&
          ("href" in wayIn ? (
            <a href={wayIn.href} target="_blank" rel="noopener noreferrer" aria-label={wayIn.label} title={wayIn.label} className={WAY_IN}>
              <wayIn.Icon size={16} aria-hidden />
            </a>
          ) : (
            <button type="button" onClick={wayIn.run} aria-label={wayIn.label} title={wayIn.label} className={WAY_IN}>
              <wayIn.Icon size={16} aria-hidden />
            </button>
          ))}
        <button
          type="button"
          aria-label="关闭"
          onClick={onClose}
          className="flex size-8 shrink-0 items-center justify-center rounded-full bg-fill text-label-secondary transition-colors hover:bg-fill-2"
        >
          <X size={16} strokeWidth={2.4} aria-hidden />
        </button>
      </div>
      {editing === "title" && <EditActions onCancel={cancel} onSave={() => void save()} saveDisabled={!draft.trim()} />}
      <p className="mt-1 flex items-center gap-1.5 text-[13px] text-label-secondary" style={{ paddingLeft: VALUE_START }}>
        {bar && <span aria-hidden className="size-2 shrink-0 rounded-full" style={{ background: bar }} />}
        <span className="truncate">{metaLine(board, card)}</span>
        {card.source === "agent" && <Sparkles size={12} aria-label="由 Agent 加入" className="shrink-0 text-brand" />}
      </p>

      <div className="mt-5 flex flex-col gap-4">
        <PillRow
          label="状态"
          values={board.statuses.map((status) => ({ value: status.name, text: status.label }))}
          current={card.status}
          disabled={readOnly}
          onPick={(status) => onPatch({ status })}
          plain="gray"
        />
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
            <div className="flex flex-wrap gap-1.5">
              {labels.map((label) => (
                <TagChip key={label} tag={{ text: label, tint: "#f1f1f4", ink: "#52525b" }} />
              ))}
            </div>
          </Row>
        )}
        {board.key === "input" && urlField && (
          <Row label={urlField.label}>
            {editing === "url" ? (
              lineInput(urlField)
            ) : (
              <div className="flex items-center gap-1.5">
                <ValueBox field={urlField} value={url} disabled={readOnly} onEdit={() => start("url")} />
                {url && !readOnly && (
                  <SoftButton onClick={() => void grabTitle()} disabled={fetching}>
                    {fetching && <RefreshCw size={13} className="animate-spin" aria-hidden />}
                    {fetching ? "抓取中" : "抓取标题"}
                  </SoftButton>
                )}
              </div>
            )}
          </Row>
        )}
        {linkField && linkField.editable && (
          <Row label={linkField.label}>
            {editing === "link" ? (
              lineInput(linkField)
            ) : (
              <div className="flex items-center gap-1.5">
                <ValueBox field={linkField} value={link} disabled={readOnly} onEdit={() => start("link")} />
                {link && board.key === "input" && <SoftButton onClick={onOpenDraft}>打开</SoftButton>}
              </div>
            )}
          </Row>
        )}
        {board.key === "study" && target && (
          <Row label="项目落点">
            <span className="text-[15px] leading-6 break-words">{target}</span>
          </Row>
        )}
        {board.key === "study" && codeField && codeFolder && (
          <Row label={codeField.label}>
            <div className="flex items-center gap-1.5">
              <ValueBox field={codeField} value={codeFolder} disabled />
              <SoftButton onClick={() => onOpenFolder("code")}>打开</SoftButton>
            </div>
          </Row>
        )}
        {bodyField && (
          <Row label={bodyField.label}>
            {editing === "body" ? (
              <>
                <textarea
                  value={draft}
                  onChange={(event) => setDraft(event.target.value)}
                  onKeyDown={onKey}
                  rows={3}
                  autoFocus
                  aria-label={bodyField.label}
                  placeholder="可选"
                  className="w-full resize-y rounded-[10px] bg-fill/60 p-3 text-[15px] leading-6 outline-none placeholder:text-label-tertiary"
                />
                <EditActions onCancel={cancel} onSave={() => void save()} saveDisabled={false} />
              </>
            ) : bodyField.editable && !readOnly ? (
              <button
                type="button"
                onClick={() => start("body")}
                aria-label={`修改${bodyField.label}`}
                className="flex min-h-9 w-full items-start justify-between gap-2.5 rounded-[10px] bg-fill/60 px-3 py-1.5 text-left text-[15px] leading-6 transition-colors hover:bg-fill-2 active:opacity-70"
              >
                <span className={cn("min-w-0 flex-1 whitespace-pre-wrap break-words", !card.body && "text-label-tertiary")}>
                  {card.body || emptyNote}
                </span>
                <Pencil size={14} aria-hidden className="mt-1 shrink-0 text-brand" />
              </button>
            ) : (
              <div className="w-full rounded-[10px] bg-fill/60 px-3 py-1.5 text-[15px] leading-6 whitespace-pre-wrap break-words">
                {card.body || <span className="text-label-tertiary">{emptyNote}</span>}
              </div>
            )}
          </Row>
        )}
      </div>

      {links.length > 0 ? (
        <div className="mt-4 flex h-9 items-center justify-center gap-8 text-[15px] font-semibold">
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
