import { useEffect, useRef, useState } from 'react'
import { activeCue, captions, type Cue } from './captions'
import { ArrowLeft, Captions, Pause, Play, RotateCcw, RotateCw, SkipForward, X } from 'lucide-react'
import { clip, display, elapsed, image, remaining, successor, type Title } from './catalog'
import { Art, Iris, message, useCinema } from './ui'
import { key, platform } from './remote'

export interface Screening {
  item: Title
  queue?: Title[]
}
function format(n: number) {
  const s = Math.floor(n || 0)
  return [Math.floor(s / 3600), Math.floor(s / 60) % 60, s % 60]
    .slice(s >= 3600 ? 0 : 1)
    .map((v, i) => (i ? String(v).padStart(2, '0') : String(v)))
    .join(':')
}
export function Player({ screening, close }: { screening: Screening; close: () => void }) {
  const { api, play } = useCinema()
  const { item, queue } = screening
  const ref = useRef<HTMLVideoElement>(null)
  const [title, set] = useState<Title>()
  const [time, setTime] = useState(0)
  const [cues, setCues] = useState<Cue[]>([])
  const [enabled, enable] = useState(true)
  const line = enabled && activeCue(cues, time + (title?.subtitle?.time_offset || 0))
  useEffect(() => {
    const url = title?.subtitle?.url
    if (!url?.startsWith('https://')) return
    const controller = new AbortController()
    fetch(url, { credentials: 'omit', signal: controller.signal })
      .then((res) => (res.ok ? res.text() : ''))
      .then((text) => setCues(captions(text)))
      .catch(() => {})
    return () => controller.abort()
  }, [title])
  const [duration, setDuration] = useState(0)
  const [error, fail] = useState('')
  const [paused, pause] = useState(false)
  const [busy, wait] = useState(true)
  const [cancelled, cancel] = useState(false)
  const [visible, show] = useState(true)
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  const next = title && !cancelled && successor(title, queue)
  const seconds = next && remaining(time, duration)
  const advance = () => (next ? play(next, queue?.slice(1)) : close())
  function reveal() {
    show(true)
    clearTimeout(timer.current)
    timer.current = setTimeout(() => show(false), 3500)
  }
  function toggle() {
    const v = ref.current!
    if (v.paused) v.play().catch(() => fail('O aparelho não conseguiu reproduzir este vídeo.'))
    else v.pause()
    reveal()
  }
  function seek(delta: number) {
    const v = ref.current!
    if (Number.isFinite(v.duration)) v.currentTime = Math.min(v.duration, Math.max(0, v.currentTime + delta))
    reveal()
  }
  useEffect(() => {
    const v = ref.current!
    const start = performance.now()
    let dead = false,
      last = -1,
      startup: number | undefined,
      stall = 0,
      stalled = 0,
      played = 0,
      since = 0
    let failed = false
    let pending = Promise.resolve()
    function save() {
      if (!v.duration || !Number.isFinite(v.currentTime) || v.currentTime <= 0) return
      const time = Math.floor(v.currentTime)
      if (last === time) return
      last = time
      pending = pending
        .then(() =>
          api.post<void>('/movies/progress/', { hash: item.preview_episode?.hash || item.hash, time }),
        )
        .catch(() => {})
    }
    function stopClock() {
      if (since) played += performance.now() - since
      if (stall) stalled += performance.now() - stall
      since = stall = 0
    }
    v.onwaiting = () => {
      stopClock()
      if (startup != null) stall = performance.now()
      wait(true)
    }
    v.onplaying = () => {
      stopClock()
      since = performance.now()
      startup ??= since - start
      pause(false)
      wait(false)
      reveal()
    }
    v.onpause = () => {
      stopClock()
      save()
      pause(true)
    }
    v.ontimeupdate = () => {
      setTime(v.currentTime)
      if (Math.abs(v.currentTime - last) >= 10) save()
    }
    v.ondurationchange = () => {
      if (Number.isFinite(v.duration)) setDuration(v.duration)
    }
    v.onerror = () => {
      failed = true
      fail('Vídeo indisponível ou formato incompatível com esta TV.')
    }
    api
      .playable(item)
      .then((t) => {
        if (dead) return
        set(t)
        v.onloadedmetadata = () => {
          const resume = elapsed(t, v.duration)
          if (resume > 0 && resume < v.duration * 0.95) v.currentTime = resume
          v.play().catch(() => {
            if (!dead) {
              pause(true)
              wait(false)
            }
          })
        }
        v.src = clip(t)!
      })
      .catch((e) => {
        if (!dead) {
          failed = true
          fail(message(e))
        }
      })
    const suspend = () => {
      if (document.hidden) {
        v.pause()
        save()
      }
    }
    document.addEventListener('visibilitychange', suspend)
    window.addEventListener('pagehide', save)
    return () => {
      dead = true
      clearTimeout(timer.current)
      document.removeEventListener('visibilitychange', suspend)
      window.removeEventListener('pagehide', save)
      stopClock()
      save()
      v.onplaying =
        v.onpause =
        v.onwaiting =
        v.onerror =
        v.ontimeupdate =
        v.onloadedmetadata =
        v.ondurationchange =
          null
      v.pause()
      v.removeAttribute('src')
      v.load()
      if (startup != null || failed)
        api
          .post('/cinema/quality/', {
            hash: item.preview_episode?.hash || item.hash,
            client: platform,
            failed,
            startup_ms: startup == null ? undefined : Math.round(startup),
            played_ms: Math.round(played),
            stalled_ms: Math.round(stalled),
            surface: queue ? 'matinee' : 'other',
          })
          .catch(() => {})
    }
  }, [])
  useEffect(() => {
    function remote(e: KeyboardEvent) {
      const command = key(e)
      e.preventDefault()
      if (command === 'back' && seconds) {
        cancel(true)
        return
      }
      if (command === 'back' || command === 'stop' || (error && command === 'Enter')) return close()
      if (command === 'ArrowLeft' || command === 'rewind') seek(-10)
      else if (command === 'ArrowRight' || command === 'forward') seek(10)
      else if (command === 'Enter' && seconds) advance()
      else if (
        ['Enter', 'toggle', ' '].includes(command) ||
        (command === 'play' && paused) ||
        (command === 'pause' && !paused)
      )
        toggle()
      else if (command === 'ArrowDown' && seconds) cancel(true)
      else if (command === 'ArrowUp' && cues.length) {
        enable(!enabled)
        reveal()
      } else reveal()
    }
    document.addEventListener('keydown', remote)
    return () => document.removeEventListener('keydown', remote)
  })
  return (
    <div className="player" onMouseMove={reveal}>
      <video ref={ref} playsInline onClick={toggle} onEnded={advance} />
      {line && (
        <div className="subtitle" style={{ bottom: visible || paused ? 184 : 100 }}>
          <span>{line}</span>
        </div>
      )}
      {busy && !error && <Iris size={92} />}
      {error ? (
        <button className="primary" onClick={close}>
          <ArrowLeft />
          {error} Voltar
        </button>
      ) : (
        <>
          {(visible || paused) && (
            <div className="controls">
              <button className="round" aria-label="Fechar" onClick={close}>
                <X />
              </button>
              <div className="transport">
                <button className="round" aria-label="Voltar 10 segundos" onClick={() => seek(-10)}>
                  <RotateCcw />
                </button>
                <button className="round" aria-label={paused ? 'Reproduzir' : 'Pausar'} onClick={toggle}>
                  {paused ? <Play /> : <Pause />}
                </button>
                <button className="round" aria-label="Avançar 10 segundos" onClick={() => seek(10)}>
                  <RotateCw />
                </button>
                <h2>{display(title || item)}</h2>
                {!!cues.length && (
                  <button
                    className="pill"
                    aria-label="Legendas"
                    aria-pressed={enabled}
                    onClick={() => enable(!enabled)}
                  >
                    <Captions />↑ Legendas
                  </button>
                )}
                <span>
                  {format(time)} / {format(duration)}
                </span>
              </div>
              <div
                className="timeline"
                onClick={(e) => {
                  const r = e.currentTarget.getBoundingClientRect()
                  if (duration) ref.current!.currentTime = (duration * (e.clientX - r.left)) / r.width
                }}
              >
                <div className="progress" style={{ width: (duration ? (100 * time) / duration : 0) + '%' }} />
              </div>
            </div>
          )}
          {seconds && next && (
            <div className="upnext">
              <button onClick={advance}>
                <Art src={image(next)} />
                <small>
                  {queue ? 'A seguir' : 'Próximo episódio'}
                  {seconds <= 10 ? ' · ' + seconds + ' s' : ''}
                </small>
                <strong>{display(next)}</strong>
                <SkipForward />
              </button>
              <button onClick={() => cancel(true)}>↓ Cancelar</button>
            </div>
          )}
        </>
      )}
    </div>
  )
}
