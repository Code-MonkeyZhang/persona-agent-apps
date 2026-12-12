/** A local file of a card, a note or a draft, read as plain text inside the panel. */

import { useEffect, useState } from "react"
import { api, ApiError } from "@/lib/api"
import type { BoardKey, Note } from "@/lib/types"
import { BarButton } from "@/components/parts"
import { Sheet, type SheetVariant } from "@/components/Sheet"

export interface NoteTarget {
  board: BoardKey
  id: string
  /** What the file is called when its name is not known yet. */
  title: string
}

export function NoteSheet({ target, onClose, variant }: { target: NoteTarget | null; onClose: () => void; variant: SheetVariant }) {
  const [note, setNote] = useState<Note | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setNote(null)
    setError(null)
    if (!target) return
    let current = true
    api
      .note(target.board, target.id)
      .then((loaded) => {
        if (current) setNote(loaded)
      })
      .catch((caught: unknown) => {
        if (current) setError(caught instanceof ApiError ? caught.message : String(caught))
      })
    return () => {
      current = false
    }
  }, [target])

  return (
    <Sheet
      open={target !== null}
      onOpenChange={(open) => !open && onClose()}
      title={note?.name ?? target?.title ?? ""}
      variant={variant}
      bodyClassName="px-4"
      leading={<BarButton onClick={onClose}>关闭</BarButton>}
    >
      {error ? (
        <p className="text-[14px] text-[#b91c1c]">{error}</p>
      ) : note ? (
        <>
          <pre className="font-sans text-[14px] leading-relaxed whitespace-pre-wrap break-words text-label">{note.content}</pre>
          {note.truncated && <p className="pt-3 text-[12px] text-label-secondary">文件较长，只显示了前面一部分。</p>}
        </>
      ) : (
        <p className="text-[14px] text-label-secondary">读取中…</p>
      )}
      <div className="h-4" />
    </Sheet>
  )
}
