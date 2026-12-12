/** Settings shared by the Motion gestures of the panel. */

/** The settle curve for anything that snaps back into place. */
export const SETTLE = { duration: 0.28, ease: [0.32, 0.72, 0, 1] as [number, number, number, number] }

/** How a card leaves the list once a swipe has carried it far enough. */
export const LEAVE = { duration: 0.22, ease: [0.4, 0, 1, 1] as [number, number, number, number] }

/** How far a card has to travel before letting go moves it to the next status. */
export const SWIPE_TRIGGER = 80

/** How long a finger has to rest on a card before its menu opens. */
export const LONG_PRESS_MS = 480
