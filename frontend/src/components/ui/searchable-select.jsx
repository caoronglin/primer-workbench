import * as React from "react"
import { Check, ChevronDown, Search, X } from "lucide-react"

import { cn } from "@/lib/utils"

const SearchableSelect = React.forwardRef(({
  className,
  id,
  value,
  onValueChange,
  onBlur,
  options = [],
  placeholder,
  searchPlaceholder,
  emptyText,
  clearLabel,
  searchable = true,
  disabled = false,
  "aria-label": ariaLabel,
  "aria-describedby": ariaDescribedBy,
  "aria-invalid": ariaInvalid,
}, forwardedRef) => {
  const [open, setOpen] = React.useState(false)
  const [query, setQuery] = React.useState("")
  const [openAbove, setOpenAbove] = React.useState(false)
  const rootRef = React.useRef(null)
  const triggerRef = React.useRef(null)
  const searchRef = React.useRef(null)
  const listboxId = React.useId()

  const selected = options.find((option) => option.value === value)
  const normalizedQuery = query.trim().toLocaleLowerCase()
  const filteredOptions = searchable && normalizedQuery
    ? options.filter((option) => String(option.label).toLocaleLowerCase().includes(normalizedQuery))
    : options

  const setRefs = React.useCallback((node) => {
    triggerRef.current = node
    if (typeof forwardedRef === "function") forwardedRef(node)
    else if (forwardedRef) forwardedRef.current = node
  }, [forwardedRef])

  const close = React.useCallback(() => {
    setOpen(false)
    setQuery("")
  }, [])

  const openMenu = React.useCallback(() => {
    if (disabled) return
    const rect = triggerRef.current?.getBoundingClientRect()
    if (rect) {
      const spaceBelow = window.innerHeight - rect.bottom
      const spaceAbove = rect.top
      // Prefer opening below when a compact picker fits above the fixed status rail.
      setOpenAbove(spaceBelow < 280 && spaceAbove > spaceBelow)
    }
    setOpen(true)
  }, [disabled])

  React.useEffect(() => {
    if (!open) return undefined
    const onPointerDown = (event) => {
      if (!rootRef.current?.contains(event.target)) close()
    }
    const onKeyDown = (event) => {
      if (event.key === "Escape") {
        event.preventDefault()
        close()
        triggerRef.current?.focus()
      }
    }
    document.addEventListener("pointerdown", onPointerDown)
    document.addEventListener("keydown", onKeyDown)
    const focusTimer = searchable ? window.setTimeout(() => searchRef.current?.focus(), 0) : null
    return () => {
      if (focusTimer != null) window.clearTimeout(focusTimer)
      document.removeEventListener("pointerdown", onPointerDown)
      document.removeEventListener("keydown", onKeyDown)
    }
  }, [close, open, searchable])

  const selectOption = (nextValue) => {
    onValueChange?.(nextValue)
    close()
    triggerRef.current?.focus()
  }

  const handleTriggerKeyDown = (event) => {
    if (event.key === "ArrowDown" || event.key === "Enter" || event.key === " " || event.key === "Spacebar") {
      event.preventDefault()
      openMenu()
    }
  }

  return (
    <div ref={rootRef} className={cn("relative min-w-0", className)}>
      <button
        ref={setRefs}
        id={id}
        type="button"
        role="combobox"
        aria-controls={listboxId}
        aria-expanded={open}
        aria-haspopup="listbox"
        aria-label={ariaLabel}
        aria-describedby={ariaDescribedBy}
        aria-invalid={ariaInvalid}
        disabled={disabled}
        onClick={() => (open ? close() : openMenu())}
        onKeyDown={handleTriggerKeyDown}
        onBlur={onBlur}
        className={cn(
          "flex h-10 w-full items-center justify-between gap-2 rounded-lg border border-border bg-surface px-3 py-2 text-left text-sm shadow-xs outline-none transition-[background-color,border-color,box-shadow] duration-150 ease-out",
          "hover:border-primary/45 hover:bg-primary/[0.035] focus-visible:border-primary focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1 focus-visible:ring-offset-background",
          "aria-[invalid=true]:border-destructive aria-[invalid=true]:focus-visible:ring-destructive/25 disabled:cursor-not-allowed disabled:border-border disabled:bg-muted/55 disabled:text-muted-foreground disabled:opacity-100",
        )}
      >
        <span className={cn("min-w-0 flex-1 truncate", !selected && "text-muted-foreground")}>{selected?.label || placeholder}</span>
        <ChevronDown className={cn("h-4 w-4 shrink-0 text-muted-foreground transition-transform duration-150", open && "rotate-180")} aria-hidden="true" />
      </button>

      {open && (
        <div className={cn("searchable-select-popover absolute z-50 w-full rounded-lg border border-border bg-surface p-1.5 shadow-md", openAbove ? "bottom-full mb-1" : "top-full mt-1")}>
          {searchable && <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
            <input
              ref={searchRef}
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && filteredOptions.length === 1) {
                  event.preventDefault()
                  selectOption(filteredOptions[0].value)
                }
              }}
              placeholder={searchPlaceholder}
              aria-label={searchPlaceholder}
              className="h-8 w-full rounded-md border border-border bg-background py-1 pl-8 pr-7 text-xs outline-none placeholder:text-muted-foreground focus-visible:border-primary focus-visible:ring-2 focus-visible:ring-ring"
            />
            {query && <button type="button" onClick={() => setQuery("")} className="absolute right-1.5 top-1/2 flex h-5 w-5 -translate-y-1/2 items-center justify-center rounded text-muted-foreground hover:bg-muted hover:text-foreground" aria-label={clearLabel}><X className="h-3.5 w-3.5" /></button>}
          </div>}
          <div id={listboxId} role="listbox" aria-labelledby={id} className={cn("searchable-select-options overflow-y-auto overscroll-contain", searchable && "mt-1")}>
            {filteredOptions.length > 0 ? filteredOptions.map((option) => {
              const selectedOption = option.value === value
              return (
                <button
                  key={option.value}
                  type="button"
                  role="option"
                  aria-selected={selectedOption}
                  onClick={() => selectOption(option.value)}
                  className={cn(
                    "flex min-h-8 w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm transition-colors",
                    selectedOption ? "bg-primary/10 font-medium text-primary" : "text-foreground hover:bg-muted",
                  )}
                >
                  <Check className={cn("h-3.5 w-3.5 shrink-0", selectedOption ? "opacity-100" : "opacity-0")} aria-hidden="true" />
                  <span className="min-w-0 truncate">{option.label}</span>
                </button>
              )
            }) : (
              <p className="px-2 py-3 text-center text-xs text-muted-foreground">{emptyText}</p>
            )}
          </div>
        </div>
      )}
    </div>
  )
})
SearchableSelect.displayName = "SearchableSelect"

export { SearchableSelect }
