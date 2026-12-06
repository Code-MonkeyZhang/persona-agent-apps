import { clsx, type ClassValue } from "clsx"
import { twMerge } from "tailwind-merge"

/** Class list helper that lets later utilities win over earlier ones. */
export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}
