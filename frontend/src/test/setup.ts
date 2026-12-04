import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { MotionGlobalConfig } from 'motion/react'
import { afterEach } from 'vitest'

MotionGlobalConfig.skipAnimations = true // no real animations (and no Web Animations API needed) in unit tests
afterEach(() => cleanup())

// happy-dom rejects `Animation.finished` with an AbortError whenever a running animation is cancelled (a page transition
// unmounting, say). Nothing awaits that promise, so mark it handled instead of failing the whole run on it.
const AnimationProto = (globalThis as { Animation?: { prototype: { cancel: () => void; finished?: Promise<unknown> } } }).Animation?.prototype
if (AnimationProto) {
  const cancel = AnimationProto.cancel
  AnimationProto.cancel = function (this: { finished?: Promise<unknown> }) {
    this.finished?.catch(() => {})
    return cancel.call(this)
  }
}
