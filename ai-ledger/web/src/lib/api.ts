/** JSON and WebSocket access to the app's own server, mounted under a reverse proxy. */

import type { Bootstrap, Category, Kind, StorageUsage, Summary, Transaction } from "./types"

/**
 * The prefix the host mounts the app under, always ending in a slash.
 * The desktop entry lives at `/apps/{name}/` and the mobile entry at `/apps/{name}/mobile`,
 * so the mobile suffix is stripped before anything is resolved.
 */
function mountBase(): string {
  let path = window.location.pathname.replace(/\/mobile\/?$/, "/")
  if (!path.endsWith("/")) path = path.slice(0, path.lastIndexOf("/") + 1)
  return path
}

export const BASE = mountBase()
export const SOCKET_URL = `${window.location.protocol === "https:" ? "wss" : "ws"}://${window.location.host}${BASE}ws`

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message)
    this.name = "ApiError"
  }
}

function parse(text: string): unknown {
  try {
    return JSON.parse(text)
  } catch {
    return null
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${BASE}api${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init.headers ?? {}) },
  })
  const text = await response.text()
  const data = text ? parse(text) : null
  if (!response.ok) {
    const message = (data as { error?: string } | null)?.error ?? `请求失败（${response.status}）`
    throw new ApiError(response.status, message)
  }
  return data as T
}

const json = (body: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body) })

export interface EntryInput {
  kind: Kind
  amount: string | number
  categoryId: string
  title: string
  merchant?: string | null
  note?: string | null
  occurredAt?: string | null
}

export interface CategoryInput {
  kind: Kind
  name: string
  symbolName: string
  colorHex: string
  aliases: string[] | string
}

export const api = {
  bootstrap: () => request<Bootstrap>("/bootstrap"),

  transactions: (from: string, to: string) =>
    request<{ transactions: Transaction[]; summary: Summary }>(`/transactions?from=${encodeURIComponent(from)}&to=${encodeURIComponent(to)}`),
  createTransaction: (input: EntryInput) => request<Transaction>("/transactions", json(input)),
  updateTransaction: (id: string, input: Partial<EntryInput>) =>
    request<Transaction>(`/transactions/${encodeURIComponent(id)}`, { ...json(input), method: "PATCH" }),
  deleteTransaction: (id: string) =>
    request<{ ok: boolean }>(`/transactions/${encodeURIComponent(id)}`, { method: "DELETE" }),

  createCategory: (input: CategoryInput) => request<Category>("/categories", json(input)),
  updateCategory: (id: string, input: Partial<CategoryInput> & { isEnabled?: boolean }) =>
    request<Category>(`/categories/${encodeURIComponent(id)}`, { ...json(input), method: "PATCH" }),

  exportJson: () => request<Record<string, unknown>>("/export/json"),
  exportCsv: async () => {
    const response = await fetch(`${BASE}api/export/csv`)
    if (!response.ok) throw new ApiError(response.status, "导出失败")
    return response.text()
  },
  importJson: (content: unknown) => request<{ imported: number }>("/import/json", json(content)),
  loadDemo: () => request<{ loaded: number; demo: boolean }>("/demo", { method: "POST" }),
  exitDemo: () => request<{ demo: boolean }>("/demo", { method: "DELETE" }),
  clearTransactions: () => request<{ cleared: number }>("/clear-transactions", { method: "POST" }),
  storage: () => request<StorageUsage>("/storage"),
}

export function downloadText(filename: string, content: string, type: string): void {
  const url = URL.createObjectURL(new Blob([content], { type }))
  const anchor = document.createElement("a")
  anchor.href = url
  anchor.download = filename
  document.body.append(anchor)
  anchor.click()
  anchor.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
