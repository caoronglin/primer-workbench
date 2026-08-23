/**
 * Versioned localStorage wrapper.
 *
 * When the stored version doesn't match the requested version, the stored value is
 * discarded (and optionally migrated) so the app never sees stale-shaped data.
 */

function getKey(namespace, version) {
  return `${namespace}@v${version}`
}

/**
 * Read a versioned value from localStorage.
 * @param {string} namespace
 * @param {number} version
 * @param {any} [fallback=null]
 * @param {(oldValue: any, oldVersion: number) => any} [migrate] optional migration
 * @returns {any}
 */
export function readVersioned(namespace, version, fallback = null, migrate) {
  if (typeof window === "undefined") return fallback
  try {
    // Try exact version first
    const exactRaw = window.localStorage.getItem(getKey(namespace, version))
    if (exactRaw != null) {
      try { return JSON.parse(exactRaw) } catch { return fallback }
    }
    // Scan for any older version and migrate
    if (migrate) {
      for (let v = version - 1; v >= 1; v -= 1) {
        const oldRaw = window.localStorage.getItem(getKey(namespace, v))
        if (oldRaw != null) {
          let oldValue
          try { oldValue = JSON.parse(oldRaw) } catch { continue }
          const migrated = migrate(oldValue, v)
          if (migrated !== undefined) {
            writeVersioned(namespace, version, migrated)
            return migrated
          }
        }
      }
    }
    return fallback
  } catch {
    return fallback
  }
}

/**
 * Write a versioned value to localStorage.
 */
export function writeVersioned(namespace, version, value) {
  if (typeof window === "undefined") return
  try {
    window.localStorage.setItem(getKey(namespace, version), JSON.stringify(value))
  } catch { /* quota exceeded */ }
}

/**
 * Clear all known versions of a namespace.
 */
export function clearVersioned(namespace, maxVersion = 20) {
  if (typeof window === "undefined") return
  try {
    for (let v = 1; v <= maxVersion; v += 1) {
      window.localStorage.removeItem(getKey(namespace, v))
    }
  } catch { /* ignore */ }
}

/**
 * React hook-style versioned storage factory. Returns { get, set, clear }.
 * (For a hook that subscribes to state changes, use useDebouncedStorage with a versioned key.)
 */
export function versionedStorage(namespace, version, fallback = null, migrate) {
  return {
    get: () => readVersioned(namespace, version, fallback, migrate),
    set: (value) => writeVersioned(namespace, version, value),
    clear: () => clearVersioned(namespace, version + 1),
    key: getKey(namespace, version),
  }
}
