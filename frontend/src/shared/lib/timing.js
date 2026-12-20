/**
 * Shared motion timing, mirroring Ant Design's motion language (motion.ant.design):
 * eases come from the same two curves as `--ant-motion-ease-out` /
 * `--ant-motion-ease-in-out` in theme.css, durations from `--ant-motion-duration-*`.
 * Keeping the numbers in one place is what stops an animated list from feeling
 * faster than the panel it sits in.
 */
export const EASE_OUT = [0.215, 0.61, 0.355, 1]
export const EASE_IN_OUT = [0.645, 0.045, 0.355, 1]

export const DURATION = {
  fast: 120, // press / hover feedback
  mid: 200, // small enter/leave
  slow: 300, // panel and page transitions
}

export const STAGGER_MS = 24
