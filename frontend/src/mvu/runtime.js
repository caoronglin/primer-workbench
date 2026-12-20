import { useCallback, useEffect, useRef, useState } from "react"

/**
 * Strict MVU (Model-View-Update) runtime for Primer3 Workbench.
 *
 * Guarantees frontend/backend isolation:
 *  - Model:  immutable plain JS state snapshot
 *  - Update: pure function (model, msg) => [nextModel, cmd | null] (zero side effects)
 *  - Effect: isolated async command interpreter executing backend HTTP calls and dispatching result Msgs
 *  - View:   pure function of (model, dispatch) — never invokes fetch() directly
 */
export const Cmd = {
  none: () => null,
  effect: (type, payload) => ({ type, payload }),
}

export function useMVU(initModel, updateFn, runEffect) {
  const [model, setModel] = useState(() => (typeof initModel === "function" ? initModel() : initModel))
  const modelRef = useRef(model)
  modelRef.current = model
  const mountedRef = useRef(true)

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
    }
  }, [])

  const dispatch = useCallback(
    (msg) => {
      const [nextModel, cmd] = updateFn(modelRef.current, msg)
      modelRef.current = nextModel
      setModel(nextModel)
      if (cmd && runEffect) {
        Promise.resolve(runEffect(cmd, (nextMsg) => {
          if (mountedRef.current) dispatch(nextMsg)
        })).catch((err) => {
          if (mountedRef.current) {
            dispatch({ type: "EFFECT_FAILED", error: err?.message || String(err) })
          }
        })
      }
    },
    [updateFn, runEffect],
  )

  return [model, dispatch]
}
