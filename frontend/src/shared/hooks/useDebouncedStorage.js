import { useEffect, useRef, useState, useCallback } from "react"

/**
 * Debounced persistence to localStorage (default) or a custom storage adapter.
 *
 * @param {string} key - Storage key
 * @param {any} initialValue - Default value if nothing is stored
 * @param {object} [opts]
 * @param {number} [opts.debounce=300] - Debounce delay in ms
 * @param {Storage} [opts.storage=localStorage] - Storage implementing getItem/setItem
 * @param {function} [opts.serialize=JSON.stringify]
 * @param {function} [opts.deserialize=JSON.parse]
 * @returns {[any, function(value: any), { flush: () => void, clear: () => void }]}
 */
export function useDebouncedStorage(key, initialValue, opts = {}) {
  const {
    debounce = 300,
    storage = typeof window !== "undefined" ? window.localStorage : null,
    serialize = JSON.stringify,
    deserialize = JSON.parse,
  } = opts

  const [value, setValueState] = useState(() => {
    if (!storage) return initialValue
    try {
      const raw = storage.getItem(key)
      return raw != null ? deserialize(raw) : initialValue
    } catch {
      return initialValue
    }
  })

  const timerRef = useRef(null)
  const valueRef = useRef(value)
  const setValue = useCallback((nextValue) => {
    setValueState((previous) => {
      const next = typeof nextValue === "function" ? nextValue(previous) : nextValue
      valueRef.current = next
      return next
    })
  }, [])

  const flush = useCallback(() => {
    if (timerRef.current) {
      clearTimeout(timerRef.current)
      timerRef.current = null
    }
    if (storage) {
      try {
        storage.setItem(key, serialize(valueRef.current))
      } catch {
        /* quota exceeded or serialization error — ignore */
      }
    }
  }, [key, storage, serialize])

  // Persist a high-frequency stream without updating the hook state. This is
  // useful for react-hook-form watch subscriptions: the form already owns the
  // current values, so mirroring every keystroke into React state only causes a
  // full page render.
  const persist = useCallback((nextValue) => {
    valueRef.current = nextValue
    if (timerRef.current) clearTimeout(timerRef.current)
    timerRef.current = setTimeout(() => {
      timerRef.current = null
      if (storage) {
        try {
          storage.setItem(key, serialize(valueRef.current))
        } catch { /* ignore */ }
      }
    }, debounce)
  }, [debounce, key, storage, serialize])

  useEffect(() => {
    timerRef.current = setTimeout(() => {
      timerRef.current = null
      if (storage) {
        try {
          storage.setItem(key, serialize(value))
        } catch { /* ignore */ }
      }
    }, debounce)
    return () => {
      // Route changes unmount pages without firing pagehide; persist the newest
      // value synchronously so navigation cannot lose the last keystroke.
      flush()
    }
  }, [key, value, debounce, storage, serialize, flush])

  // Flush on pagehide so data isn't lost on navigation
  useEffect(() => {
    const handle = () => flush()
    window.addEventListener("pagehide", handle)
    return () => window.removeEventListener("pagehide", handle)
  }, [flush])

  const clear = useCallback(() => {
    if (storage) storage.removeItem(key)
    setValue(initialValue)
  }, [key, storage, initialValue, setValue])

  return [value, setValue, { flush, clear, persist }]
}

export default useDebouncedStorage
