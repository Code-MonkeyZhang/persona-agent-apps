/** Payload shapes of the panel API, named after the reference app's models. */

export type Kind = "expense" | "income"
export type Source = "manual" | "agent" | "imported"
export type Action = "create" | "update" | "delete"
export type Period = "week" | "month" | "year"

export interface Category {
  id: string
  kind: Kind
  name: string
  symbolName: string
  colorHex: string
  isDefault: boolean
  isEnabled: boolean
  sortOrder: number
  aliases: string[]
  createdAt: string
  updatedAt: string
}

export interface Transaction {
  id: string
  kind: Kind
  amountMinor: number
  currencyCode: string
  occurredAt: string
  categoryID: string
  title: string
  merchant: string | null
  note: string | null
  source: Source
  clientRequestID: string | null
  createdAt: string
  updatedAt: string
}

export interface Summary {
  expenseMinor: number
  incomeMinor: number
  balanceMinor: number
}

/** The entry the Agent's latest write touched, sent along with the agent change signal. */
export interface AgentChange {
  action: Action
  transactionId: string
  /** When the entry took place, so the list can jump to its month. */
  occurredAt: string
}

export interface Bootstrap {
  version: string
  schemaVersion: number
  now: string
  /** True while the panel shows demo data instead of the real ledger. */
  demo: boolean
  categories: Category[]
}

export interface StorageUsage {
  localDataBytes: number
}
