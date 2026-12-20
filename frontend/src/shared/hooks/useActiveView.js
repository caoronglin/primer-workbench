import { useSyncExternalStore } from "react"

/**
 * The view the shell is currently showing.
 *
 * `App` writes it and the nav rail reads it for its "you are here" indicator.
 * It travels through a tiny external store instead of through App → Header →
 * Sidebar props because the rail is mounted from `App` through two children
 * that have nothing to do with navigation; threading a prop down would add a
 * re-render path for every intermediate component.
 */
let currentView = null
const listeners = new Set()

export function setActiveView(view) {
  if (view === currentView) return
  currentView = view
  listeners.forEach((listener) => listener())
}

export function getActiveView() {
  return currentView
}

export function subscribeActiveView(listener) {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function useActiveView() {
  return useSyncExternalStore(subscribeActiveView, getActiveView, getActiveView)
}
