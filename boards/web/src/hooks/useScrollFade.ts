/**
 * The mask that fades the top and the bottom edge of a scrolling body, in the
 * shape the design system sets for a container without a scrollbar. An edge
 * fades only while more content lies beyond it, so a body at rest shows no
 * fade and the fade of an end is gone once that end is reached.
 */

import { useCallback, useMemo, useRef, useState } from "react"

/** How far an edge reaches into the body, in pixels. */
const FADE_SIZE = 48
/**
 * The opacity of the stop in the middle of an edge and where it sits, as a
 * share of the height of the edge. The first half of an edge stays faint and
 * the rest returns to full, so the content vanishes close to the edge.
 */
const MID_OPACITY = 0.35
const MID_RATIO = 0.55

/**
 * The ref for a scrolling body and the mask to draw on it. The ref is a
 * callback, so a body that mounts while a sheet opens is picked up as it
 * arrives and let go when the sheet closes.
 */
export function useScrollFade(fadeSize = FADE_SIZE) {
  const [up, setUp] = useState(false)
  const [down, setDown] = useState(false)
  // The callback ref is built once, so the listener of a body is removed through the cleanup kept here.
  const cleanup = useRef<(() => void) | null>(null)

  const scrollRef = useCallback(
    (element: HTMLDivElement | null) => {
      cleanup.current?.()
      cleanup.current = null
      if (!element) return

      const update = () => {
        // A pixel of slack keeps an edge at rest when a fractional line height leaves a fraction of a pixel to scroll.
        setUp(element.scrollTop > 1)
        setDown(element.scrollTop + element.clientHeight < element.scrollHeight - 1)
      }

      update()
      element.addEventListener("scroll", update, { passive: true })
      // What a sheet shows changes height while it is open, when a note loads or a value is being changed, and that never changes the height of the body itself.
      const observer = new ResizeObserver(update)
      observer.observe(element)
      if (element.firstElementChild) observer.observe(element.firstElementChild)

      cleanup.current = () => {
        element.removeEventListener("scroll", update)
        observer.disconnect()
      }
    },
    [],
  )

  const maskImage = useMemo(() => {
    const mid = Math.round(fadeSize * MID_RATIO)
    const top = `transparent, rgba(0, 0, 0, ${MID_OPACITY}) ${mid}px, #000 ${fadeSize}px`
    const bottom = `#000 calc(100% - ${fadeSize}px), rgba(0, 0, 0, ${MID_OPACITY}) calc(100% - ${mid}px), transparent`
    if (up && down) return `linear-gradient(to bottom, ${top}, ${bottom})`
    if (down) return `linear-gradient(to bottom, ${bottom})`
    if (up) return `linear-gradient(to bottom, ${top})`
    return undefined
  }, [up, down, fadeSize])

  return { scrollRef, maskImage }
}
