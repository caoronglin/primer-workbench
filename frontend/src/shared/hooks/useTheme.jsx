/**
 * useTheme / ThemeProvider
 *
 * Light/dark theme hook with:
 *   - localStorage persistence (key: "primer3-theme")
 *   - system preference as default (prefers-color-scheme)
 *   - live reaction to system preference changes when user hasn't chosen explicitly
 *   - sync <meta name="theme-color"> for browser chrome
 */
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react"

const STORAGE_KEY = "primer3-theme"
const ThemeContext = createContext({
  theme: "light",
  resolvedTheme: "light",
  setTheme: () => {},
  toggleTheme: () => {},
})

function getSystemTheme() {
  if (typeof window === "undefined") return "light"
  return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches
    ? "dark"
    : "light"
}

function readStoredTheme() {
  if (typeof window === "undefined") return "light"
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY)
    if (stored === "dark" || stored === "light") return stored
  } catch {
    /* ignore */
  }
  return getSystemTheme()
}

function applyThemeClass(theme) {
  const root = document.documentElement
  if (theme === "dark") root.classList.add("dark")
  else root.classList.remove("dark")
  // Set data attribute for CSS selectors
  root.dataset.theme = theme
}

function updateMetaThemeColor(theme) {
  try {
    const light = "#f8fafc"
    const dark = "#0b1220"
    // Update any existing meta tags
    const metas = document.querySelectorAll('meta[name="theme-color"]')
    metas.forEach((m) => {
      const media = m.getAttribute("media") || ""
      if (media.includes("dark")) {
        m.setAttribute("content", dark)
      } else if (media.includes("light")) {
        m.setAttribute("content", light)
      } else {
        m.setAttribute("content", theme === "dark" ? dark : light)
      }
    })
  } catch {
    /* ignore */
  }
}

export function ThemeProvider({ children, defaultTheme }) {
  const [theme, setThemeState] = useState(() => defaultTheme || readStoredTheme())

  // Apply class + persist + sync meta
  useEffect(() => {
    applyThemeClass(theme)
    updateMetaThemeColor(theme)
    try {
      window.localStorage.setItem(STORAGE_KEY, theme)
    } catch {
      /* ignore */
    }
  }, [theme])

  // React to system preference changes (only when user hasn't set an explicit value
  // that differs from the system theme at load time is already applied; we follow
  // system changes only if there is no stored explicit override).
  useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return
    let storedExplicit = null
    try {
      storedExplicit = window.localStorage.getItem(STORAGE_KEY)
    } catch {
      /* ignore */
    }
    if (storedExplicit === "dark" || storedExplicit === "light") return

    const mql = window.matchMedia("(prefers-color-scheme: dark)")
    const onChange = (e) => {
      setThemeState(e.matches ? "dark" : "light")
    }
    if (mql.addEventListener) mql.addEventListener("change", onChange)
    else if (mql.addListener) mql.addListener(onChange) // Safari < 14
    return () => {
      if (mql.removeEventListener) mql.removeEventListener("change", onChange)
      else if (mql.removeListener) mql.removeListener(onChange)
    }
  }, [])

  const setTheme = useCallback((t) => {
    if (t !== "dark" && t !== "light") return
    setThemeState(t)
  }, [])

  const toggleTheme = useCallback(() => {
    setThemeState((prev) => (prev === "dark" ? "light" : "dark"))
  }, [])

  const value = useMemo(
    () => ({ theme, resolvedTheme: theme, setTheme, toggleTheme }),
    [theme, setTheme, toggleTheme],
  )
  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
}

export function useTheme() {
  return useContext(ThemeContext)
}

export default useTheme
