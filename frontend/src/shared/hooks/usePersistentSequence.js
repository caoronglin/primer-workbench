import { useCallback, useEffect, useRef, useState } from "react"
import { del, get, set } from "idb-keyval"

const CACHE_KEY = "primer3-workspace-sequence-v1"
const DEBOUNCE_MS = 300

/**
 * Persist the active workspace sequence outside the file input element.
 * IndexedDB avoids localStorage quota limits for larger FASTA uploads while
 * keeping the current text immediately available to the app shell.
 */
export function usePersistentSequence(initialValue = "", initialName = "") {
  const [value, setValue] = useState(initialValue)
  const [name, setName] = useState(initialName)
  const [ready, setReady] = useState(false)
  const timerRef = useRef(null)
  const valueRef = useRef(value)
  const nameRef = useRef(name)
  const changedBeforeHydrationRef = useRef(false)
  valueRef.current = value
  nameRef.current = name

  useEffect(() => {
    let active = true
    get(CACHE_KEY)
      .then((cached) => {
        if (!active || changedBeforeHydrationRef.current || !cached?.sequence) return
        const cachedSequence = String(cached.sequence)
        const cachedName = String(cached.name || "")
        setValue(cachedSequence)
        setName(cachedName)
        valueRef.current = cachedSequence
        nameRef.current = cachedName
      })
      .catch(() => {})
      .finally(() => {
        if (active) setReady(true)
      })
    return () => { active = false }
  }, [])

  const persist = useCallback(() => {
    if (timerRef.current) {
      clearTimeout(timerRef.current)
      timerRef.current = null
    }
    return set(CACHE_KEY, {
      sequence: valueRef.current,
      name: nameRef.current,
      updatedAt: Date.now(),
    }).catch(() => {})
  }, [])

  const update = useCallback((nextValue, metadata = {}) => {
    changedBeforeHydrationRef.current = true
    const next = String(nextValue ?? "")
    setValue(next)
    if (Object.prototype.hasOwnProperty.call(metadata, "name")) {
      const nextName = String(metadata.name || "")
      setName(nextName)
      nameRef.current = nextName
    } else if (next !== valueRef.current) {
      // Provenance truthfulness: the stored filename described the old
      // content, so an edited value without a new name must not keep claiming
      // it still comes from that file. Re-applying the identical value keeps
      // the name because the content is unchanged.
      setName("")
      nameRef.current = ""
    }
    valueRef.current = next
    if (timerRef.current) clearTimeout(timerRef.current)
    timerRef.current = setTimeout(() => { persist() }, DEBOUNCE_MS)
  }, [persist])

  useEffect(() => () => { persist() }, [persist])

  const clear = useCallback(() => {
    changedBeforeHydrationRef.current = true
    if (timerRef.current) clearTimeout(timerRef.current)
    setValue("")
    setName("")
    valueRef.current = ""
    nameRef.current = ""
    del(CACHE_KEY).catch(() => {})
  }, [])

  return [value, update, { name, ready, persist, clear }]
}

export default usePersistentSequence
