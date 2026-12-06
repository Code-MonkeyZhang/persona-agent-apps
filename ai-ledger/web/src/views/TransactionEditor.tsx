/** The manual entry sheet, used for both adding and editing an entry. */

import { useEffect, useState } from "react"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { FieldInput, FieldTextarea, FormRow, FormSection, Segmented } from "@/components/form"
import { BarButton, CategoryBadge } from "@/components/parts"
import { IosAlert, Sheet } from "@/components/Sheet"
import { ApiError } from "@/lib/api"
import { decimalString, fromInputValue, toInputValue } from "@/lib/format"
import type { Category, Kind, Transaction } from "@/lib/types"
import { useLedger } from "@/store/LedgerProvider"

const KINDS: readonly { value: Kind; label: string }[] = [
  { value: "expense", label: "支出" },
  { value: "income", label: "收入" },
]

export function TransactionEditor({ open, transaction, onOpenChange }: {
  open: boolean
  transaction: Transaction | null
  onOpenChange: (open: boolean) => void
}) {
  const { categories, createTransaction, updateTransaction, deleteTransaction } = useLedger()
  const [kind, setKind] = useState<Kind>("expense")
  const [amount, setAmount] = useState("")
  const [categoryId, setCategoryId] = useState("")
  const [title, setTitle] = useState("")
  const [merchant, setMerchant] = useState("")
  const [note, setNote] = useState("")
  const [occurredAt, setOccurredAt] = useState(() => toInputValue(new Date()))
  const [error, setError] = useState<string | null>(null)
  const [confirmDelete, setConfirmDelete] = useState(false)

  const available = categories.filter((category) => category.kind === kind && category.isEnabled)

  // Every opening starts from the entry being edited, or from a blank expense.
  useEffect(() => {
    if (!open) return
    const nextKind = transaction?.kind ?? "expense"
    const first = categories.find((category) => category.kind === nextKind && category.isEnabled)
    setKind(nextKind)
    setAmount(transaction ? decimalString(transaction.amountMinor) : "")
    setCategoryId(transaction?.categoryID ?? first?.id ?? "")
    setTitle(transaction?.title ?? "")
    setMerchant(transaction?.merchant ?? "")
    setNote(transaction?.note ?? "")
    setOccurredAt(toInputValue(transaction ? new Date(transaction.occurredAt) : new Date()))
    setError(null)
  }, [open, transaction, categories])

  const changeKind = (next: Kind) => {
    setKind(next)
    setCategoryId(categories.find((category) => category.kind === next && category.isEnabled)?.id ?? "")
  }

  const save = async () => {
    const moment = fromInputValue(occurredAt)
    try {
      if (!moment) throw new ApiError(400, "账目时间无法识别")
      const input = { kind, amount, categoryId, title, merchant, note, occurredAt: moment.toISOString() }
      if (transaction) await updateTransaction(transaction.id, input)
      else await createTransaction(input)
      onOpenChange(false)
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : String(caught))
    }
  }

  const remove = async () => {
    if (!transaction) return
    try {
      await deleteTransaction(transaction.id)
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
        title={transaction ? "编辑明细" : "手动记账"}
        leading={
          <BarButton onClick={() => onOpenChange(false)}>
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
        <div className="px-4 pt-1">
          <Segmented value={kind} onChange={changeKind} options={KINDS} className="mb-6" />
        </div>
        <FormSection title="账目">
          <FormRow label="金额">
            <FieldInput
              value={amount}
              onChange={(event) => setAmount(event.target.value)}
              placeholder="0.00"
              inputMode="decimal"
              aria-label="金额"
            />
          </FormRow>
          <FormRow label="分类">
            <Select value={categoryId} onValueChange={setCategoryId}>
              <SelectTrigger
                size="sm"
                aria-label="分类"
                className="w-auto border-0 bg-transparent px-0 py-0 text-[17px] shadow-none focus-visible:ring-0 data-[size=sm]:h-auto [&_svg]:text-brand"
              >
                <SelectValue placeholder="请选择" />
              </SelectTrigger>
              <SelectContent position="popper" className="w-[228px] rounded-[14px]">
                {available.map((category: Category) => (
                  <SelectItem key={category.id} value={category.id} className="h-11 rounded-[8px] py-0 text-[17px]">
                    <CategoryBadge category={category} size={24} />
                    {category.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </FormRow>
          <FormRow label="标题">
            <FieldInput
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              placeholder="例如：午饭"
              aria-label="标题"
            />
          </FormRow>
          <FormRow label="商户">
            <FieldInput
              value={merchant}
              onChange={(event) => setMerchant(event.target.value)}
              placeholder="可选"
              aria-label="商户"
            />
          </FormRow>
          <FormRow label="时间">
            <FieldInput
              type="datetime-local"
              value={occurredAt}
              onChange={(event) => setOccurredAt(event.target.value)}
              aria-label="时间"
              className="[&::-webkit-calendar-picker-indicator]:opacity-60"
            />
          </FormRow>
        </FormSection>
        <FormSection title="备注">
          <div className="px-4 py-1">
            <FieldTextarea
              value={note}
              onChange={(event) => setNote(event.target.value)}
              placeholder="补充说明（可选）"
              rows={2}
              aria-label="备注"
            />
          </div>
        </FormSection>
        {transaction && (
          <div className="px-4 pb-2">
            <button
              type="button"
              onClick={() => setConfirmDelete(true)}
              className="h-11 w-full rounded-[16px] bg-card text-center text-[17px] text-ios-red transition-colors hover:bg-label/5 active:bg-label/10"
            >
              删除这笔账
            </button>
          </div>
        )}
      </Sheet>

      <IosAlert
        open={error !== null}
        onOpenChange={() => setError(null)}
        title="无法保存"
        message={error ?? "未知错误"}
        actions={[{ label: "知道了", cancel: true }]}
      />
      <IosAlert
        open={confirmDelete}
        onOpenChange={setConfirmDelete}
        title="删除后可从 AI 成功卡撤销吗？手动删除不可撤销。"
        actions={[
          { label: "删除", destructive: true, onClick: () => void remove() },
          { label: "取消", cancel: true },
        ]}
      />
    </>
  )
}
