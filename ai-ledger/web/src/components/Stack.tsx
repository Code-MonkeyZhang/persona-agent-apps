/** A push navigation stack, the web stand-in for the reference app's NavigationStack. */

import { createContext, useContext, useMemo, useState, type ReactNode } from "react"
import { cn } from "@/lib/utils"

interface Screen {
  key: string
  render: () => ReactNode
}

interface StackApi {
  /** Slide a new page in on top of the current one. */
  push: (render: () => ReactNode) => void
  /** Drop the top page. */
  pop: () => void
  /** How many pages sit above the root. */
  depth: number
}

const StackContext = createContext<StackApi | null>(null)

/** The push and pop handle of the nearest NavigationStack. */
export function useStack(): StackApi {
  const value = useContext(StackContext)
  if (!value) throw new Error("useStack must be used inside NavigationStack")
  return value
}

/**
 * Renders the root page and every pushed page on top of it. Covered pages stay
 * mounted but hidden, so their scroll position and form state survive a pop.
 */
export function NavigationStack({ root, className }: { root: ReactNode; className?: string }) {
  const [screens, setScreens] = useState<Screen[]>([])

  const api = useMemo<StackApi>(
    () => ({
      push: (render) => setScreens((previous) => [...previous, { key: crypto.randomUUID(), render }]),
      pop: () => setScreens((previous) => previous.slice(0, -1)),
      depth: screens.length,
    }),
    [screens.length],
  )

  return (
    <StackContext.Provider value={api}>
      <div className={cn("relative h-full overflow-hidden", className)}>
        <div className={cn("absolute inset-0", screens.length > 0 && "invisible")}>{root}</div>
        {screens.map((screen, index) => (
          <div
            key={screen.key}
            aria-hidden={index < screens.length - 1}
            className={cn("absolute inset-0 animate-slide-in bg-page", index < screens.length - 1 && "invisible")}
          >
            {screen.render()}
          </div>
        ))}
      </div>
    </StackContext.Provider>
  )
}
