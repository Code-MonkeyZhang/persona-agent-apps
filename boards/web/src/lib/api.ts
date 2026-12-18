/** JSON and WebSocket access to the app's own server, mounted under a reverse proxy. */

import type { BoardKey, Bootstrap, Card, CardInput, MoveResult, Note, TaskState } from "./types"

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
    const message = (data as { error?: string } | null)?.error ?? `请求失败，HTTP ${response.status}`
    throw new ApiError(response.status, message)
  }
  return data as T
}

const json = (body: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body) })

/** A card id may hold a slash, so every piece of it travels as one path segment. */
const segment = (id: string) => encodeURIComponent(id)

export const api = {
  bootstrap: () => request<Bootstrap>("/bootstrap"),

  cards: (board: BoardKey) =>
    request<{ board: BoardKey; cards: Card[]; task: TaskState }>(`/boards/${board}`),
  create: (board: BoardKey, input: CardInput) => request<Card>(`/boards/${board}/cards`, json(input)),
  patch: (board: BoardKey, id: string, input: CardInput) =>
    request<Card>(`/boards/${board}/cards/${segment(id)}`, { ...json(input), method: "PATCH" }),
  remove: (board: BoardKey, id: string) =>
    request<{ ok: boolean }>(`/boards/${board}/cards/${segment(id)}`, { method: "DELETE" }),
  move: (board: BoardKey, ids: string[], status: string | null) =>
    request<MoveResult>(`/boards/${board}/move`, json({ ids, status })),
  note: (board: BoardKey, id: string) => request<Note>(`/boards/${board}/cards/${segment(id)}/note`),
  /** Reads the title of the page a card points at. The server makes it the title of the card. */
  fetchTitle: (board: BoardKey, id: string) =>
    request<Card>(`/boards/${board}/cards/${segment(id)}/title`, { method: "POST" }),
  openFolder: (board: BoardKey, id: string, kind: "transcripts" | "code") =>
    request<{ path: string }>(`/boards/${board}/cards/${segment(id)}/open`, json({ kind })),

  /** force asks for a request to GitHub even when a sync just ran. */
  syncTasks: (force = false) =>
    request<{ syncedAt: string; count: number; skipped?: boolean }>(`/tasks/sync${force ? "?force=1" : ""}`, { method: "POST" }),
  github: () => request<{ configured: boolean; owner: string; project: number }>("/settings/github"),
  saveToken: (token: string) =>
    request<TaskState & { login: string }>("/settings/github", { ...json({ token }), method: "PUT" }),
  clearToken: () => request<{ ok: boolean }>("/settings/github", { method: "DELETE" }),
}
