type Samsung = {
  tvinputdevice: { registerKey(name: string): void }
  application: { getCurrentApplication(): { exit(): void } }
}
const samsung = (window as Window & { tizen?: Samsung }).tizen
export const platform = document.documentElement.dataset.platform!
export function exit() {
  if (samsung) samsung.application.getCurrentApplication().exit()
  else window.close()
}

const media: Record<number, string> = {
  10252: 'toggle',
  415: 'play',
  19: 'pause',
  413: 'stop',
  412: 'rewind',
  417: 'forward',
}
export function key(e: KeyboardEvent) {
  if ([461, 10009, 27].includes(e.keyCode) || e.key === 'Escape') return 'back'
  if (e.keyCode === 8 && !(e.target instanceof HTMLInputElement)) return 'back'
  return (
    media[e.keyCode] ||
    (
      { 37: 'ArrowLeft', 38: 'ArrowUp', 39: 'ArrowRight', 40: 'ArrowDown', 13: 'Enter' } as Record<
        number,
        string
      >
    )[e.keyCode] ||
    e.key
  )
}
export function focusFirst(root: ParentNode = document) {
  const el =
    root.querySelector<HTMLElement>('[data-start]:not(:disabled)') ||
    root.querySelector<HTMLElement>('button:not(:disabled),input')
  el?.focus()
}
export function move(direction: string) {
  const origin = document.activeElement
  const scope = document.querySelector('[role=dialog]') || document
  if (!origin || !scope.contains(origin) || origin === document.body) return focusFirst(scope)
  const a = origin.getBoundingClientRect()
  const vertical = direction === 'ArrowUp' || direction === 'ArrowDown'
  const sign = direction === 'ArrowLeft' || direction === 'ArrowUp' ? -1 : 1
  let best = Infinity
  let target: HTMLElement | undefined
  const scale = window.innerWidth / 1920
  for (const el of scope.querySelectorAll<HTMLElement>('button:enabled,input:enabled')) {
    if (el === origin) continue
    const b = el.getBoundingClientRect()
    if (!b.width) continue
    const row = el.closest('.strip')
    if (row && origin.closest('.strip') !== row) {
      const bounds = row.getBoundingClientRect()
      if (b.left > bounds.right - 10 || b.right < bounds.left + 10) continue
    }
    const dx = (b.left + b.right - a.left - a.right) / 2
    const dy = (b.top + b.bottom - a.top - a.bottom) / 2
    const distance = (vertical ? dy : dx) * sign
    if (distance < 7 * scale) continue
    const across = Math.abs(vertical ? dx : dy)
    const gap = vertical
      ? Math.max(a.left - b.right, b.left - a.right, 0)
      : Math.max(a.top - b.bottom, b.top - a.bottom, 0)
    let score = distance + across * 0.45 + gap * 3
    if (vertical && Boolean(origin.closest('nav')) !== Boolean(el.closest('nav'))) continue
    if (!vertical && origin.closest('.actions') && origin.closest('.actions') === el.closest('.actions'))
      score *= 0.3
    if (origin.closest('.strip') && !vertical && row === origin.closest('.strip')) score *= 0.25
    if (score < best) {
      best = score
      target = el
    }
  }
  target?.focus({ preventScroll: true })
  target?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
}
export function install() {
  const scale = () => {
    const ratio = Math.min(innerWidth / 1920, innerHeight / 1080)
    const tv = document.getElementById('tv')!
    tv.style.transform = 'scale(' + ratio + ')'
    tv.style.left = (innerWidth - 1920 * ratio) / 2 + 'px'
    tv.style.top = (innerHeight - 1080 * ratio) / 2 + 'px'
  }
  scale()
  window.addEventListener('resize', scale)
  for (const name of [
    'MediaPlayPause',
    'MediaPlay',
    'MediaPause',
    'MediaStop',
    'MediaRewind',
    'MediaFastForward',
  ]) {
    try {
      samsung?.tvinputdevice.registerKey(name)
    } catch {
      /* Optional on basic remotes. */
    }
  }
  document.addEventListener('mousemove', (event) => {
    if (!event.movementX && !event.movementY) return
    const button = (event.target as HTMLElement)?.closest('button')
    if (button && !button.disabled && button !== document.activeElement) button.focus({ preventScroll: true })
  })
}
