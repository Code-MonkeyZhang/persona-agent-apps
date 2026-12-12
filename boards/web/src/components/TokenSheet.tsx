/** Asking for the GitHub token the task board is mirrored with. */

import { useEffect, useState } from "react"
import { ApiError } from "@/lib/api"
import type { TaskState } from "@/lib/types"
import { BarButton, PrimaryButton } from "@/components/parts"
import { IosAlert, Sheet, type SheetVariant } from "@/components/Sheet"

export function TokenSheet({
  open,
  onOpenChange,
  variant,
  task,
  onSave,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  variant: SheetVariant
  task: TaskState
  onSave: (token: string) => Promise<void>
}) {
  const [token, setToken] = useState("")
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (open) setError(null)
  }, [open])

  const save = async () => {
    if (!token.trim()) {
      setError("Token 不能为空")
      return
    }
    setBusy(true)
    try {
      await onSave(token.trim())
      setToken("")
      onOpenChange(false)
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : String(caught))
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <Sheet
        open={open}
        onOpenChange={(next) => !busy && onOpenChange(next)}
        title="连接 GitHub Project"
        variant={variant}
        bodyClassName="px-4"
        leading={
          <BarButton onClick={() => onOpenChange(false)} disabled={busy}>
            取消
          </BarButton>
        }
        footer={
          <PrimaryButton onClick={() => void save()} disabled={busy}>
            保存并连接
          </PrimaryButton>
        }
      >
        <p className="text-[14px] leading-relaxed text-[#3f3f46]">
          任务看板是 GitHub Project 的镜像，读写它需要一个带 project 与 repo 权限的 Personal Access Token。
          终端执行 gh auth token 可以拿到。Token 只存在桌面机的看板数据库里，桌面和手机共用，不会回传给面板。
        </p>
        <p className="pt-3 text-[12px] text-label-secondary">
          当前镜像的是 {task.owner} 的第 {task.project} 号 Project
        </p>
        <textarea
          value={token}
          onChange={(event) => setToken(event.target.value)}
          rows={3}
          spellCheck={false}
          autoCapitalize="off"
          autoCorrect="off"
          placeholder="ghp_… 或 github_pat_…"
          aria-label="GitHub Token"
          className="mt-3 w-full rounded-[10px] bg-fill/60 p-3 font-mono text-[13px] outline-none placeholder:text-label-tertiary"
        />
      </Sheet>
      <IosAlert open={error !== null} onOpenChange={() => setError(null)} title="无法连接" message={error ?? ""} actions={[{ label: "知道了", cancel: true }]} />
    </>
  )
}
