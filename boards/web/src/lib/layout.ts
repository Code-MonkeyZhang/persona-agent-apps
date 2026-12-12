/** How much room the panel has, which decides how its parts are laid out. */

import { useEffect, useState } from "react"
import type { Platform } from "./types"

export interface Frame {
  /** Where the detail of a card opens: a sheet from the bottom edge, or a dialog in the middle. */
  layout: "sheet" | "dialog"
  /** Every status is a column of its own. A desktop panel has a mouse to drag with, a phone swipes one column at a time. */
  kanban: boolean
  /** From this width on the search sits in the row and the buttons carry a word. */
  wide: boolean
  compact: boolean
  tiny: boolean
}

/** From this width on the search sits in the row. */
export const WIDE_FROM = 720
/** Below this a desktop panel folds the filters after the second one and its search away. A phone keeps them all. */
export const COMPACT_BELOW = 420
/** Below this the status strip drops its counts. */
export const TINY_BELOW = 360

function frameOf(platform: Platform, width: number): Frame {
  const desktop = platform === "desktop"
  return {
    layout: desktop ? "dialog" : "sheet",
    kanban: desktop,
    wide: width >= WIDE_FROM,
    compact: desktop && width < COMPACT_BELOW,
    tiny: width < TINY_BELOW,
  }
}

/** The frame of the panel now, followed while it is resized. */
export function useFrame(platform: Platform): Frame {
  const [frame, setFrame] = useState(() => frameOf(platform, window.innerWidth))
  useEffect(() => {
    const update = () => setFrame(frameOf(platform, window.innerWidth))
    window.addEventListener("resize", update)
    return () => window.removeEventListener("resize", update)
  }, [platform])
  return frame
}
