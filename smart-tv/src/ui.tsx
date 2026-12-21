import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import {
  Bookmark,
  ChevronLeft,
  ChevronRight,
  CircleAlert,
  Compass,
  Heart,
  Info,
  ListPlus,
  Pause,
  Play,
  ThumbsDown,
  ThumbsUp,
  Volume2,
  VolumeX,
} from 'lucide-react'
import { catalogCopy } from '../../frontend/src/lib/catalogCopy'
import type { API } from './api'
import {
  clip,
  display,
  endpoint,
  id,
  image,
  percent,
  series,
  unique,
  type Title,
  type Library,
} from './catalog'
import { focusFirst } from './remote'

export type Section =
  | 'Hoje'
  | 'Explorar'
  | 'Filmes'
  | 'Bibliotecas'
  | 'Mostras'
  | 'Minha lista'
  | 'Minhas playlists'
  | 'Buscar'
  | 'Astra'
  | 'Perfil'
export type Route =
  | { page: Section; library?: Library; hash?: string; mood?: string }
  | { page: 'Ficha' | 'Playlist'; item: Title }
  | { page: 'Acervo'; label: string; hash: string }
export interface Cinema {
  api: API
  go: (route: Route) => void
  back: () => void
  play: (t: Title, queue?: Title[]) => void
  notify: (message: string) => void
  saved: Record<string, boolean>
  save: (item: Title, value: boolean) => void
  previews: boolean
  sound: boolean
  togglePreview: () => void
  toggleSound: () => void
  active: boolean
  revision: number
}
export const Session = createContext<Cinema>(null!)
export const useCinema = () => useContext(Session)
export const translate = (s: string) => catalogCopy(s, 'pt')
export const message = (e: unknown) => (e instanceof Error ? e.message : 'Tente novamente.')
export function useData<T>(key: string, load: () => Promise<T>, delay = 0) {
  const [data, setData] = useState<{ key: string; value?: T; error?: string }>()
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    let ignore = false
    const timer = setTimeout(
      () =>
        load()
          .then((value) => {
            if (!ignore) setData({ key, value })
          })
          .catch((e) => {
            if (!ignore) setData({ key, error: message(e) })
          }),
      delay,
    )
    return () => {
      ignore = true
      clearTimeout(timer)
    }
  }, [key, retry])
  const latest = data?.key === key ? data : undefined
  return [
    latest?.value,
    latest?.error ? (
      <button
        className="pill"
        onClick={() => {
          setData(undefined)
          setRetry(retry + 1)
        }}
      >
        <CircleAlert />
        {latest.error} Tentar de novo
      </button>
    ) : (
      <div className="loading">
        <Iris /> Carregando…
      </div>
    ),
  ] as const
}
export function Iris({ size = 46 }: { size?: number }) {
  return (
    <svg className="iris" width={size} height={size} viewBox="-50 -50 100 100" aria-hidden>
      {Array.from({ length: 24 }, (_, i) => (
        <path key={i} transform={'rotate(' + i * 15 + ')'} d="M-2-49H4L2-18H-1Z" fill="currentColor" />
      ))}
    </svg>
  )
}
export const Logo = () => (
  <div className="logo">
    <img src="art/j.svg" alt="" />
    John<b>FLIX</b>
  </div>
)
export function Heading({ text, detail = false }: { text: string; detail?: boolean }) {
  const words = text.split(' ')
  const last = words.pop()
  const fontSize = detail
    ? text.length > 26
      ? 78
      : 109
    : text.length > 40
      ? 75
      : text.length > 23
        ? 97
        : text.length > 12
          ? 126
          : 158
  return (
    <h1 style={{ fontSize }}>
      {words.join(' ')} <i>{last}</i>
    </h1>
  )
}
export const Edition = ({ children }: { children: ReactNode }) => (
  <div className="edition">
    <Iris />
    {children}
    <span />
  </div>
)
export function Meta({ t }: { t: Title }) {
  const minutes = Math.round((t.duration || 0) / 60)
  const items = [
    t.date?.slice(0, 4),
    translate(t.genre?.[0]?.name || ''),
    minutes ? (minutes >= 60 ? Math.floor(minutes / 60) + 'h ' : '') + (minutes % 60) + 'min' : '',
    t.tmdb_rating && Number(t.tmdb_rating) > 0 ? '★ ' + Number(t.tmdb_rating).toFixed(1) : '',
  ]
  return (
    <div className="meta">
      {items.filter(Boolean).map((v, i) => (
        <span key={i}>{v}</span>
      ))}
    </div>
  )
}
export function Art({ src }: { src?: string }) {
  return src ? (
    <img
      className="art"
      src={src}
      loading="lazy"
      alt=""
      onError={(e) => {
        e.currentTarget.style.visibility = 'hidden'
      }}
      onLoad={(e) => {
        e.currentTarget.style.visibility = 'visible'
      }}
    />
  ) : null
}

// TVs often have only one hardware decoder. Hand it off before loading a new clip.
let releasePrevious: (() => void) | undefined
export function Preview({ item, delay }: { item: Title; delay: number }) {
  const { active, previews, sound } = useCinema()
  const ref = useRef<HTMLVideoElement>(null)
  const src = clip(item)
  useEffect(() => {
    const v = ref.current
    if (!v || !src || !active || !previews || matchMedia('(prefers-reduced-motion: reduce)').matches) return
    let timer: ReturnType<typeof setTimeout>
    let start = 0
    function stop() {
      clearTimeout(timer)
      if (!v || !v.hasAttribute('src')) return
      v.pause()
      v.style.opacity = '0'
      v.removeAttribute('src')
      v.load()
    }
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (!entry.isIntersecting || entry.intersectionRatio < 0.35) return stop()
        timer = setTimeout(() => {
          releasePrevious?.()
          releasePrevious = stop
          v.src = src
        }, delay)
      },
      { threshold: [0.35] },
    )
    observer.observe(v)
    v.onloadedmetadata = () => {
      start = Number.isFinite(v.duration) ? Math.max(0, (v.duration * 2) / 3 - 6) : 0
      v.currentTime = start
      v.play().catch(stop)
    }
    v.onplaying = () => {
      v.style.opacity = '1'
    }
    v.ontimeupdate = () => {
      if (v.currentTime > start + 12) v.currentTime = start
    }
    v.onended = () => {
      v.currentTime = start
      v.play().catch(stop)
    }
    v.onerror = stop
    return () => {
      observer.disconnect()
      v.onplaying = v.onloadedmetadata = v.onended = v.ontimeupdate = v.onerror = null
      stop()
      if (releasePrevious === stop) releasePrevious = undefined
    }
  }, [active, previews, src, delay])
  return src && active && previews ? (
    <video muted={!sound} ref={ref} playsInline className="art preview" />
  ) : null
}
export function Card({
  t,
  spotlight = false,
  wide = false,
}: {
  t: Title
  spotlight?: boolean
  wide?: boolean
}) {
  const { go, play } = useCinema()
  const [focus, setFocus] = useState(false)
  const klass = spotlight ? (wide ? 'card spotlight wide' : 'card spotlight') : 'card'
  return (
    <button
      aria-label={display(t)}
      className={klass}
      onFocus={() => setFocus(true)}
      onBlur={() => setFocus(false)}
      onKeyDown={(e) => {
        if ([10252, 415].includes(e.keyCode)) {
          e.preventDefault()
          e.stopPropagation()
          play(t)
        }
      }}
      onClick={() => go({ page: 'Ficha', item: t })}
    >
      <div className="frame">
        <Art src={spotlight && !wide ? t.cover : image(t)} />
        {focus && <Preview item={t} delay={900} />}
        {percent(t) > 0 && <div className="progress" style={{ width: percent(t) + '%' }} />}
      </div>
      <div className="caption">
        {spotlight && wide && t.reason && <small>{translate(t.reason)}</small>}
        <strong>{display(t)}</strong>
        {(!spotlight || wide) && <Meta t={t} />}
      </div>
    </button>
  )
}
export function Rail({
  name,
  items,
  more,
  spotlight,
}: {
  name: string
  items: Title[]
  more?: Route
  spotlight?: boolean
}) {
  const { go } = useCinema()
  if (!items.length) return null
  return (
    <section>
      <h2>
        {name}
        {more && (
          <button className="link" onClick={() => go(more)}>
            Ver tudo <ChevronRight />
          </button>
        )}
      </h2>
      <div className="strip">
        {unique(items).map((t, i) => (
          <Card key={t.hash} t={t} spotlight={spotlight} wide={i % 4 === 0 || !t.cover} />
        ))}
      </div>
    </section>
  )
}
function Actions({ item, playable, detail }: { item: Title; playable: Title; detail: boolean }) {
  const { go, api, play, notify, saved, save } = useCinema()
  const [busy, setBusy] = useState(false)
  const [pref, setPref] = useState<Pick<Title, 'favorite' | 'rating'>>()
  const marked = saved[item.hash] ?? item.is_watchlist
  const { favorite, rating } = pref || item
  const vote = async (change: { rating: number } | { favorite: boolean }) => {
    setBusy(true)
    try {
      setPref(await api.post('/screening/' + id(item.hash) + '/', change))
    } catch (e) {
      notify(message(e))
    } finally {
      setBusy(false)
    }
  }
  const toggle = async () => {
    setBusy(true)
    try {
      const res = await api.post<{ in_watchlist: boolean }>(
        '/' + endpoint(item) + '/' + id(item.hash) + '/toggle-watchlist/',
        { hidden: false },
      )
      save(item, res.in_watchlist)
    } catch (e) {
      notify(message(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="actions">
      <button
        data-start
        className="primary"
        onClick={() =>
          series(playable) && !playable.preview_episode
            ? detail
              ? notify('Selecione um episódio.')
              : go({ page: 'Ficha', item })
            : play(playable)
        }
      >
        <Play fill="currentColor" />
        {percent(playable) > 0 && percent(playable) < 95 ? 'Continuar' : 'Assistir'}
      </button>
      <button
        className="round"
        aria-label={marked ? 'Remover da lista' : 'Minha lista'}
        aria-pressed={!!marked}
        onClick={() => !busy && toggle()}
      >
        <Bookmark fill={marked ? 'currentColor' : 'none'} />
      </button>
      {!detail && (
        <button className="round" aria-label="Ver ficha" onClick={() => go({ page: 'Ficha', item })}>
          <Info />
        </button>
      )}
      {detail && !series(item) && (
        <>
          <button
            className="round"
            aria-label="Favorito"
            aria-pressed={!!favorite}
            onClick={() => !busy && vote({ favorite: !favorite })}
          >
            <Heart fill={favorite ? 'currentColor' : 'none'} />
          </button>
          {[1, -1].map((n) => (
            <button
              key={n}
              className="round"
              aria-label={n > 0 ? 'Gostei' : 'Não gostei'}
              aria-pressed={rating === n}
              onClick={() => !busy && vote({ rating: rating === n ? 0 : n })}
            >
              {n > 0 ? <ThumbsUp /> : <ThumbsDown />}
            </button>
          ))}
        </>
      )}
      {item.type !== 'episode' && (
        <button
          className="round"
          aria-label="Adicionar à playlist"
          onClick={() => go({ page: 'Playlist', item })}
        >
          <ListPlus />
        </button>
      )}
      {detail && (
        <button
          className="round"
          aria-label="Explorar"
          onClick={() => go({ page: 'Explorar', hash: item.hash })}
        >
          <Compass />
        </button>
      )}
    </div>
  )
}
export function Hero({
  items,
  label,
  detail = false,
  playable,
}: {
  items: Title[]
  label?: string
  detail?: boolean
  playable?: Title
}) {
  const { go, sound, previews, toggleSound, togglePreview, active } = useCinema()
  const [i, set] = useState(0)
  const [show, setShow] = useState(true)
  const current = items[i] || items[0]
  const area = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (
      active &&
      area.current &&
      (document.activeElement === document.body ||
        document.activeElement === document.querySelector('.page.current header button:first-of-type') ||
        document.activeElement?.closest('nav'))
    )
      focusFirst(area.current)
  }, [active, !!current])
  if (!current) return null
  const choose = (n: number) => set((n + items.length) % items.length)
  return (
    <div
      ref={area}
      className={detail ? 'hero detail' : 'hero'}
      onFocus={() => setShow(true)}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node)) setShow(false)
      }}
    >
      <div className="canvas" key={current.hash}>
        <Art src={image(current)} />
        {show && <Preview item={playable || current} delay={detail ? 1500 : 3200} />}
      </div>
      {detail && <Logo />}
      <div className="copy">
        <Edition>
          {label ||
            (current.library && translate(current.library)) ||
            current.series ||
            (series(current) ? 'Série' : current.type === 'episode' ? 'Episódio' : 'Em cartaz')}
        </Edition>
        <Heading text={display(current)} detail={detail} />
        <Meta t={current} />
        <p>{detail ? current.description || current.tagline : current.tagline || current.description}</p>
        <Actions key={current.hash} item={current} playable={playable || current} detail={detail} />
      </div>
      <div className="toggles">
        <button className="round" aria-label="Som da prévia" onClick={toggleSound}>
          {sound ? <Volume2 /> : <VolumeX />}
        </button>
        <button className="round" aria-label="Prévia" onClick={togglePreview}>
          {previews ? <Pause /> : <Play />}
        </button>
      </div>
      {items.length > 1 && (
        <div className="slides">
          <button className="round" aria-label="Anterior" onClick={() => choose(i - 1)}>
            <ChevronLeft />
          </button>
          {items.map((t, n) => (
            <button
              key={t.hash}
              aria-label={display(t)}
              className={i === n ? 'thumb active' : 'thumb'}
              onFocus={() => set(n)}
              onClick={() => go({ page: 'Ficha', item: t })}
            >
              <Art src={image(t)} />
            </button>
          ))}
          <button className="round" aria-label="Próximo" onClick={() => choose(i + 1)}>
            <ChevronRight />
          </button>
        </div>
      )}
    </div>
  )
}
