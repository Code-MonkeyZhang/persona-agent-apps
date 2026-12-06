/** The shell shared by both entries: three tabs that load on first use and then stay mounted, under one state provider. */

import { lazy, Suspense, useState, type ComponentType, type LazyExoticComponent } from "react"
import { ChartLine, ClipboardList, Settings, type LucideIcon } from "lucide-react"
import { LedgerProvider, useLedger } from "@/store/LedgerProvider"
import { cn } from "@/lib/utils"

type Tab = "ledger" | "analytics" | "settings"

const TABS: readonly { id: Tab; label: string; icon: LucideIcon; filled: boolean }[] = [
  { id: "ledger", label: "明细", icon: ClipboardList, filled: true },
  { id: "analytics", label: "图表", icon: ChartLine, filled: false },
  { id: "settings", label: "设置", icon: Settings, filled: true },
]

/** One chunk per tab, so the charts library only loads once the analytics tab is opened. */
const VIEWS: Record<Tab, LazyExoticComponent<ComponentType>> = {
  ledger: lazy(() => import("@/views/LedgerHomeView").then((module) => ({ default: module.LedgerHomeView }))),
  analytics: lazy(() => import("@/views/AnalyticsView").then((module) => ({ default: module.AnalyticsView }))),
  settings: lazy(() => import("@/views/SettingsView").then((module) => ({ default: module.SettingsView }))),
}

export function App({ platform }: { platform: "desktop" | "mobile" }) {
  return (
    <LedgerProvider>
      <Shell platform={platform} />
    </LedgerProvider>
  )
}

function Shell({ platform }: { platform: "desktop" | "mobile" }) {
  const [tab, setTab] = useState<Tab>("ledger")
  // A tab mounts the first time it is selected and then stays mounted, so its state survives switching.
  const [visited, setVisited] = useState<Record<Tab, boolean>>({ ledger: true, analytics: false, settings: false })
  const { connected, demo } = useLedger()

  const select = (next: Tab) => {
    setTab(next)
    setVisited((previous) => (previous[next] ? previous : { ...previous, [next]: true }))
  }

  return (
    <div
      data-platform={platform}
      data-connected={connected ? "true" : "false"}
      className="flex h-dvh flex-col bg-page pt-[env(safe-area-inset-top)]"
    >
      {/* Stays on every tab, so nobody takes demo data for the real ledger. */}
      {demo && (
        <p role="note" className="shrink-0 bg-fill px-4 py-1.5 text-center text-[12px] font-medium text-label-secondary">
          演示数据，仅用于展示和调试
        </p>
      )}
      <main className="relative min-h-0 flex-1">
        {TABS.map(({ id }) => {
          const View = VIEWS[id]
          return (
            <section
              key={id}
              role="tabpanel"
              id={`panel-${id}`}
              aria-labelledby={`tab-${id}`}
              className={cn("absolute inset-0 outline-none", tab !== id && "invisible")}
            >
              {visited[id] && (
                <Suspense fallback={null}>
                  <View />
                </Suspense>
              )}
            </section>
          )
        })}
      </main>
      <nav aria-label="标签栏" className="material z-30 shrink-0 border-t border-line-strong">
        <div className="mx-auto grid w-full max-w-[760px] grid-cols-3 pb-[env(safe-area-inset-bottom)]">
          {TABS.map(({ id, label, icon: Icon, filled }) => {
            const selected = tab === id
            return (
              <button
                key={id}
                type="button"
                role="tab"
                id={`tab-${id}`}
                aria-selected={selected}
                aria-controls={`panel-${id}`}
                onClick={() => select(id)}
                className={cn(
                  "flex h-[49px] flex-col items-center justify-center gap-0.5 text-[10px] transition-colors",
                  selected ? "text-brand" : "text-label-secondary",
                )}
              >
                <Icon size={26} strokeWidth={1.8} fill={filled ? "currentColor" : "none"} aria-hidden />
                {label}
              </button>
            )
          })}
        </div>
      </nav>
    </div>
  )
}
