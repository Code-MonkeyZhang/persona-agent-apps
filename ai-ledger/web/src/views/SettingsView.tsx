/** The settings tab: categories, data tools, preferences and privacy notes. */

import { useCallback, useEffect, useRef, useState, type ReactNode } from "react"
import {
  Archive,
  Check,
  ChevronRight,
  Copy,
  Download,
  HardDrive,
  Plus,
  Table,
  Trash2,
  Upload,
  WandSparkles,
  type LucideIcon,
} from "lucide-react"
import { FieldInput, FieldTextarea, FormSection, IosSwitch } from "@/components/form"
import { BarButton, CategoryBadge, IconButton, NavBar } from "@/components/parts"
import { IosAlert, Sheet } from "@/components/Sheet"
import { NavigationStack, useStack } from "@/components/Stack"
import { api, ApiError, downloadText } from "@/lib/api"
import { KIND_TITLE, formatBytes } from "@/lib/format"
import { hexColor, iconForSymbol, PICKER_COLORS, PICKER_SYMBOLS } from "@/lib/sfSymbols"
import type { Category, Kind, StorageUsage } from "@/lib/types"
import { cn } from "@/lib/utils"
import { useLedger } from "@/store/LedgerProvider"

const messageOf = (caught: unknown) => (caught instanceof ApiError ? caught.message : String(caught))

export function SettingsView() {
  return (
    <div className="flex h-full flex-col bg-page">
      <div className="mx-auto w-full max-w-[760px] shrink-0 px-5 pt-3 pb-2">
        <h1 className="text-[34px] leading-tight font-bold">设置</h1>
      </div>
      <div className="mx-auto min-h-0 w-full max-w-[760px] flex-1">
        <NavigationStack root={<SettingsRoot />} />
      </div>
    </div>
  )
}

function SettingsRoot() {
  const { version, demo } = useLedger()
  const { push } = useStack()
  const [storage, setStorage] = useState<StorageUsage | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [confirm, setConfirm] = useState<"clearAll" | "exitDemo" | null>(null)
  const [transfer, setTransfer] = useState<TransferMode | null>(null)

  const refreshStorage = useCallback(async () => {
    try {
      setStorage(await api.storage())
    } catch {
      // The size is informational, a failed read leaves the last value in place.
    }
  }, [])

  // The sizes belong to the ledger on screen, so they are read again whenever that ledger changes.
  useEffect(() => {
    void refreshStorage()
  }, [refreshStorage, demo])

  const closeConfirm = useCallback((open: boolean) => {
    if (!open) setConfirm(null)
  }, [])

  /** Run one action of this page and report how it ended, as the only alert shown at a time. */
  const run = async (action: () => Promise<unknown>, done?: string) => {
    try {
      await action()
      setMessage(done ?? null)
    } catch (caught) {
      setMessage(messageOf(caught))
    }
  }

  const loadDemo = () => run(() => api.loadDemo(), "演示数据已载入")

  const exitDemo = () => run(() => api.exitDemo(), "已退出并清除演示数据")

  const clearAll = () =>
    run(async () => {
      await api.clearTransactions()
      await refreshStorage()
    }, "账目已清空")

  const closeTransfer = useCallback(() => setTransfer(null), [])

  return (
    <div className="h-full overflow-y-auto overscroll-contain pt-2 pb-[max(env(safe-area-inset-bottom),16px)] no-scrollbar">
      <FormSection title="账本">
        <SettingsRow label="支出分类" link onClick={() => push(() => <CategoryManager kind="expense" />)} />
        <SettingsRow label="收入分类" link onClick={() => push(() => <CategoryManager kind="income" />)} />
      </FormSection>

      <FormSection title="数据" footer="本地数据与缓存是账本数据库的实际占用。">
        <SettingsRow icon={HardDrive} label="本地数据与缓存" value={storage ? formatBytes(storage.localDataBytes) : "计算中…"} />
        <SettingsRow icon={Archive} label="导出 JSON 完整备份" onClick={() => setTransfer("json")} />
        <SettingsRow icon={Table} label="导出 CSV 明细" onClick={() => setTransfer("csv")} />
        <SettingsRow icon={Download} label="导入 JSON 备份" onClick={() => setTransfer("import")} />
        <SettingsRow
          icon={WandSparkles}
          label={demo ? "退出并清除演示数据" : "载入演示数据"}
          destructive={demo}
          onClick={() => (demo ? setConfirm("exitDemo") : void loadDemo())}
        />
        <SettingsRow icon={Trash2} label="清空全部账目" destructive onClick={() => setConfirm("clearAll")} />
      </FormSection>

      <FormSection title="偏好">
        <SettingsRow label="默认币种" value="CNY · 人民币" />
        <SettingsRow label="周起始日" value="星期一" />
      </FormSection>

      <FormSection title="隐私与关于">
        <SettingsRow label="隐私说明" link onClick={() => push(() => <PrivacyNotes />)} />
        <SettingsRow label="版本" value={version} />
      </FormSection>

      <IosAlert open={message !== null} onOpenChange={() => setMessage(null)} title="提示" message={message ?? ""} actions={[{ label: "知道了", cancel: true }]} />
      <IosAlert
        open={confirm === "clearAll"}
        onOpenChange={closeConfirm}
        title="此操作会永久删除全部账目，分类和设置会保留。"
        actions={[
          { label: "永久删除", destructive: true, onClick: () => void clearAll() },
          { label: "取消", cancel: true },
        ]}
      />
      <IosAlert
        open={confirm === "exitDemo"}
        onOpenChange={closeConfirm}
        title="将退出演示数据并删除全部演示账目，真实账本不受影响。"
        actions={[
          { label: "退出并清除", destructive: true, onClick: () => void exitDemo() },
          { label: "取消", cancel: true },
        ]}
      />
      <TransferSheet mode={transfer} onClose={closeTransfer} onMessage={setMessage} onChanged={refreshStorage} />
    </div>
  )
}

/** A switch that stays locked while its value is being saved. */
function AsyncSwitch({ checked, onSave, ariaLabel = "开关" }: { checked: boolean; onSave: (next: boolean) => Promise<void>; ariaLabel?: string }) {
  const [busy, setBusy] = useState(false)
  return (
    <IosSwitch
      checked={checked}
      disabled={busy}
      ariaLabel={ariaLabel}
      onCheckedChange={async (next) => {
        setBusy(true)
        try {
          await onSave(next)
        } finally {
          setBusy(false)
        }
      }}
    />
  )
}

function Note({ children }: { children: ReactNode }) {
  return <p className="px-4 py-2.5 text-[13px] leading-relaxed text-label-secondary">{children}</p>
}

/** A pushed page of static notes with a back button to the settings list. */
function NotesPage({ title, children }: { title: string; children: ReactNode }) {
  const { pop } = useStack()
  return (
    <div className="flex h-full flex-col">
      <NavBar title={title} backLabel="设置" onBack={pop} />
      <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain pt-2 pb-[max(env(safe-area-inset-bottom),16px)] no-scrollbar">{children}</div>
    </div>
  )
}

function PrivacyNotes() {
  return (
    <NotesPage title="隐私说明">
      <FormSection title="本地优先">
        <Note>账目保存在本机的 SQLite 数据库里。手动记账、编辑、图表和导出在离线状态下仍可使用。</Note>
        <Note>Agent 记入的账目和手动记的账目存在同一本账里。本应用不会把账目发送给任何第三方服务。</Note>
      </FormSection>
    </NotesPage>
  )
}

/** One list row. With onClick it is a button, with link it also gets the disclosure chevron. */
function SettingsRow({ icon: Icon, label, value, children, onClick, link, disabled, destructive }: {
  icon?: LucideIcon
  label: string
  value?: ReactNode
  children?: ReactNode
  onClick?: () => void
  /** Marks a row that leads to another page, which is what the chevron means on iOS. */
  link?: boolean
  disabled?: boolean
  destructive?: boolean
}) {
  const body = (
    <>
      {Icon && <Icon size={20} strokeWidth={1.9} aria-hidden className={cn("shrink-0", onClick ? "text-brand" : "text-label")} />}
      <span className={cn("min-w-0 flex-1 truncate text-[17px]", destructive && "text-ios-red")}>{label}</span>
      {children}
      {value !== undefined && <span className="shrink-0 text-right text-[15px] leading-tight text-label-secondary">{value}</span>}
      {link && <ChevronRight size={18} strokeWidth={2.4} aria-hidden className="shrink-0 text-label-secondary/60" />}
    </>
  )
  return (
    <div className="[&+&]:border-t [&+&]:border-line">
      {onClick ? (
        <button
          type="button"
          onClick={onClick}
          disabled={disabled}
          className="flex min-h-11 w-full items-center gap-3 px-4 py-1.5 text-left transition-colors hover:bg-label/5 active:bg-label/10 disabled:opacity-40 disabled:hover:bg-transparent"
        >
          {body}
        </button>
      ) : (
        <div className="flex min-h-11 items-center gap-3 px-4 py-1.5">{body}</div>
      )}
    </div>
  )
}

interface CategoryInput {
  name: string
  symbolName: string
  colorHex: string
  aliases: string
}

/** The category list of one kind with an enable switch per row. */
function CategoryManager({ kind }: { kind: Kind }) {
  const { categories, createCategory, updateCategory } = useLedger()
  const { pop } = useStack()
  const [editor, setEditor] = useState<{ open: boolean; category: Category | null }>({ open: false, category: null })
  const [error, setError] = useState<string | null>(null)

  const filtered = categories.filter((category) => category.kind === kind)

  const save = async (input: CategoryInput) => {
    const target = editor.category
    const fields = {
      name: input.name,
      symbolName: input.symbolName,
      colorHex: input.colorHex,
      aliases: input.aliases.split("、").map((alias) => alias.trim()).filter(Boolean),
    }
    if (target) await updateCategory(target.id, fields)
    else await createCategory({ kind, ...fields })
  }

  return (
    <div className="flex h-full flex-col">
      <NavBar
        title={`${KIND_TITLE[kind]}分类`}
        backLabel="设置"
        onBack={pop}
        trailing={
          <IconButton label="新建分类" onClick={() => setEditor({ open: true, category: null })}>
            <Plus size={24} strokeWidth={2.2} />
          </IconButton>
        }
      />
      <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 pt-2 pb-[max(env(safe-area-inset-bottom),16px)] no-scrollbar">
        <div className="overflow-hidden rounded-[16px] bg-card">
          {filtered.map((category, index) => (
            <div key={category.id} className={cn("flex items-center gap-3 px-4 py-1.5", index > 0 && "border-t border-line")}>
              <CategoryBadge category={category} />
              <button
                type="button"
                onClick={() => setEditor({ open: true, category })}
                className="min-w-0 flex-1 py-1 text-left transition-colors"
              >
                <div className="truncate text-[17px]">{category.name}</div>
                <div className="text-[12px] text-label-secondary">{category.isDefault ? "默认分类" : "自定义分类"}</div>
              </button>
              <AsyncSwitch
                checked={category.isEnabled}
                ariaLabel={`启用${category.name}`}
                onSave={async (next) => {
                  try {
                    await updateCategory(category.id, { isEnabled: next })
                  } catch (caught) {
                    setError(messageOf(caught))
                  }
                }}
              />
            </div>
          ))}
        </div>
      </div>

      <CategoryEditor
        open={editor.open}
        category={editor.category}
        kind={kind}
        onClose={() => setEditor({ open: false, category: null })}
        onSave={save}
      />
      <IosAlert open={error !== null} onOpenChange={() => setError(null)} title="无法保存" message={error ?? "未知错误"} actions={[{ label: "知道了", cancel: true }]} />
    </div>
  )
}

function CategoryEditor({ open, category, kind, onClose, onSave }: {
  open: boolean
  category: Category | null
  kind: Kind
  onClose: () => void
  onSave: (input: CategoryInput) => Promise<void>
}) {
  const [name, setName] = useState("")
  const [symbolName, setSymbolName] = useState("tag.fill")
  const [colorHex, setColorHex] = useState("F4A51C")
  const [aliases, setAliases] = useState("")
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!open) return
    setName(category?.name ?? "")
    setSymbolName(category?.symbolName ?? (kind === "expense" ? "tag.fill" : "banknote.fill"))
    setColorHex(category?.colorHex ?? "F4A51C")
    setAliases(category?.aliases.join("、") ?? "")
    setError(null)
  }, [open, category, kind])

  const save = async () => {
    const clean = name.trim()
    if (!clean) {
      setError("请输入分类名称")
      return
    }
    try {
      await onSave({ name: clean, symbolName, colorHex, aliases })
      onClose()
    } catch (caught) {
      setError(messageOf(caught))
    }
  }

  return (
    <>
      <Sheet
        open={open}
        onOpenChange={(next) => {
          if (!next) onClose()
        }}
        title={category ? "编辑分类" : "新建分类"}
        leading={
          <BarButton onClick={onClose}>
            取消
          </BarButton>
        }
        trailing={
          <BarButton onClick={() => void save()} className="font-semibold">
            保存
          </BarButton>
        }
        bodyClassName="pb-[max(env(safe-area-inset-bottom),16px)]"
      >
        <FormSection title="名称">
          <label className="block border-b border-line px-4">
            <span className="sr-only">分类名称</span>
            <FieldInput value={name} onChange={(event) => setName(event.target.value)} placeholder="分类名称" className="py-2.5 text-left" />
          </label>
          <label className="block px-4">
            <span className="sr-only">AI 别名</span>
            <FieldInput
              value={aliases}
              onChange={(event) => setAliases(event.target.value)}
              placeholder="AI 别名，用顿号分隔"
              className="py-2.5 text-left"
            />
          </label>
        </FormSection>
        <FormSection title="图标">
          <div className="grid grid-cols-6 gap-2 px-4 py-3">
            {PICKER_SYMBOLS.map((symbol) => {
              const Icon = iconForSymbol(symbol)
              const selected = symbolName === symbol
              return (
                <button
                  key={symbol}
                  type="button"
                  aria-label={symbol}
                  aria-pressed={selected}
                  onClick={() => setSymbolName(symbol)}
                  className={cn("flex size-10 items-center justify-center rounded-full transition-colors", selected ? "bg-brand-soft" : "hover:bg-label/5")}
                >
                  <Icon size={20} strokeWidth={1.9} className="text-label" aria-hidden />
                </button>
              )
            })}
          </div>
        </FormSection>
        <FormSection title="颜色">
          <div className="flex items-center gap-2.5 px-4 py-3">
            {PICKER_COLORS.map((color) => {
              const selected = colorHex.toUpperCase() === color.toUpperCase()
              return (
                <button
                  key={color}
                  type="button"
                  aria-label={`颜色 ${color}`}
                  aria-pressed={selected}
                  onClick={() => setColorHex(color)}
                  className="flex size-[30px] items-center justify-center rounded-full"
                  style={{ background: hexColor(color) }}
                >
                  {selected && <Check size={15} strokeWidth={3} className="text-white" aria-hidden />}
                </button>
              )
            })}
          </div>
        </FormSection>
      </Sheet>
      <IosAlert open={error !== null} onOpenChange={() => setError(null)} title="无法保存" message={error ?? "未知错误"} actions={[{ label: "知道了", cancel: true }]} />
    </>
  )
}

type TransferMode = "json" | "csv" | "import"
const TRANSFER_TITLE: Record<TransferMode, string> = {
  json: "导出 JSON 完整备份",
  csv: "导出 CSV 明细",
  import: "导入 JSON 备份",
}

/** Export with a preview plus download and copy, or import from a file or pasted text. */
function TransferSheet({ mode, onClose, onMessage, onChanged }: {
  mode: TransferMode | null
  onClose: () => void
  onMessage: (message: string) => void
  onChanged: () => Promise<void>
}) {
  const [content, setContent] = useState("")
  const [pasted, setPasted] = useState("")
  const [copied, setCopied] = useState(false)
  const [busy, setBusy] = useState(false)
  const fileInput = useRef<HTMLInputElement>(null)
  // The parent passes fresh callbacks every render, so the loading effect reads them through a ref.
  const callbacks = useRef({ onMessage, onChanged })
  callbacks.current = { onMessage, onChanged }

  useEffect(() => {
    if (!mode) return
    setCopied(false)
    setPasted("")
    if (mode === "import") {
      setContent("")
      return
    }
    let cancelled = false
    setContent("正在生成…")
    const load = mode === "json" ? api.exportJson().then((pack) => JSON.stringify(pack, null, 2)) : api.exportCsv()
    void load
      .then((text) => {
        if (!cancelled) setContent(text)
      })
      .catch((caught: unknown) => {
        if (!cancelled) setContent("")
        callbacks.current.onMessage(messageOf(caught))
      })
    return () => {
      cancelled = true
    }
  }, [mode])

  const ready = content !== "" && content !== "正在生成…"
  const stamp = new Date().toISOString().slice(0, 10)

  const importNow = async () => {
    setBusy(true)
    try {
      const { imported } = await api.importJson(pasted.trim())
      await callbacks.current.onChanged()
      callbacks.current.onMessage(imported === 0 ? "没有发现新的账目" : `已导入 ${imported} 笔账目`)
      onClose()
    } catch (caught) {
      callbacks.current.onMessage(messageOf(caught))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Sheet
      open={mode !== null}
      onOpenChange={(next) => {
        if (!next) onClose()
      }}
      title={mode ? TRANSFER_TITLE[mode] : ""}
      trailing={
        <BarButton onClick={onClose}>
          完成
        </BarButton>
      }
      bodyClassName="pb-[max(env(safe-area-inset-bottom),16px)]"
    >
      <div className="px-4 pt-1">
        {mode === "import" ? (
          <>
            <button
              type="button"
              onClick={() => fileInput.current?.click()}
              className="mb-3 flex h-11 w-full items-center justify-center gap-2 rounded-[14px] bg-card text-[17px] text-brand transition-colors hover:bg-label/5 active:bg-label/10"
            >
              <Upload size={18} aria-hidden />
              选择备份文件
            </button>
            <input
              ref={fileInput}
              type="file"
              accept=".json,application/json"
              className="hidden"
              onChange={(event) => {
                const file = event.target.files?.[0]
                event.target.value = ""
                void file?.text().then(setPasted)
              }}
            />
            <FieldTextarea
              value={pasted}
              onChange={(event) => setPasted(event.target.value)}
              placeholder="也可以把备份 JSON 粘贴到这里"
              rows={9}
              aria-label="备份内容"
              className="rounded-[14px] bg-card px-3 font-mono text-[12px]"
            />
            <button
              type="button"
              disabled={busy || !pasted.trim()}
              onClick={() => void importNow()}
              className="mt-3 h-11 w-full rounded-[14px] bg-brand text-[17px] font-semibold text-black transition-opacity disabled:opacity-40"
            >
              导入
            </button>
          </>
        ) : (
          <>
            <textarea
              readOnly
              value={content}
              rows={12}
              aria-label="导出内容预览"
              className="w-full resize-y rounded-[14px] bg-card p-3 font-mono text-[12px] leading-snug outline-none"
            />
            <div className="mt-3 flex gap-3">
              <button
                type="button"
                disabled={!ready}
                onClick={() => {
                  if (!mode) return
                  const name = `账舟-${mode === "json" ? "备份" : "明细"}-${stamp}.${mode}`
                  downloadText(name, content, mode === "json" ? "application/json" : "text/csv")
                }}
                className="flex h-11 flex-1 items-center justify-center gap-2 rounded-[14px] bg-brand text-[17px] font-semibold text-black transition-opacity disabled:opacity-40"
              >
                <Download size={18} aria-hidden />
                下载文件
              </button>
              <button
                type="button"
                disabled={!ready}
                onClick={() => {
                  void navigator.clipboard?.writeText(content)
                  setCopied(true)
                  setTimeout(() => setCopied(false), 1500)
                }}
                className="flex h-11 flex-1 items-center justify-center gap-2 rounded-[14px] bg-card text-[17px] text-brand transition-colors hover:bg-label/5 active:bg-label/10 disabled:opacity-40"
              >
                {copied ? <Check size={18} aria-hidden /> : <Copy size={18} aria-hidden />}
                {copied ? "已复制" : "复制内容"}
              </button>
            </div>
          </>
        )}
      </div>
    </Sheet>
  )
}
