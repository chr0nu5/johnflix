export interface Title {
  hash: string
  type?: string
  name?: string
  title?: string
  series?: string
  library?: string
  cover?: string
  backdrop?: string
  date?: string
  genre?: { name: string }[]
  duration?: number
  number?: number
  season_number?: number
  tmdb_rating?: number
  tagline?: string
  description?: string
  reason?: string
  is_watchlist?: boolean
  rating?: number
  favorite?: boolean
  progress?: number | { time: number }
  current_time?: number
  subtitle?: { url: string; time_offset?: number }
  video?: string
  media?: string
  preview_episode?: Title
  next_episode?: Title
  connections?: string[]
  affinity?: number
}
export interface Collection {
  id: string
  title: string
  items: Title[]
  total?: number
}
export interface Library {
  hash: string
  name: string
  items: Title[]
  cover?: string
  count: number
}
export interface Playlist {
  hash: string
  name: string
  movies?: Title[]
  series?: Title[]
}
export interface Network {
  center: Title
  neighbors: Title[]
}
export interface Feed {
  hero?: Title
  rails: { recommended: Title[]; recently_added: Title[]; continue_watching: Title[]; playlists?: Playlist[] }
  extra_rails?: Collection[]
  coverage?: { overall: { seen: number; total: number; pct: number } }
}
export type Page<T> =
  | T[]
  | { results: T[]; next?: string; has_next?: boolean; page?: number; total_pages?: number }

export const results = <T>(p: Page<T>) => (Array.isArray(p) ? p : p.results)
export const hasMore = <T>(p: Page<T>) =>
  !Array.isArray(p) && (p.has_next ?? (p.total_pages ? (p.page || 1) < p.total_pages : !!p.next))
export const display = (t: Title) => t.title || t.name || t.series || 'Episódio ' + (t.number || 1)
export const image = (t: Title) => t.backdrop || t.cover
export const clip = (t: Title) => t.video || t.preview_episode?.media || t.media
export const series = (t: Title) => t.type === 'media' || t.type === 'series' || !!t.preview_episode
export const endpoint = (t: Title) => (series(t) ? 'media' : t.type === 'episode' ? 'episodes' : 'movies')
export const id = (hash: string) => encodeURIComponent(hash)
export const pilot = (t: Title): Title => (t.preview_episode ? { ...t.preview_episode, type: 'episode' } : t)
export const listed = (p: Playlist) => [
  ...(p.movies || []),
  ...(p.series || []).map((t) => ({ ...t, type: 'media' })),
]
export const elapsed = (t: Title, duration = t.duration || 0) =>
  Math.max(
    0,
    typeof t.progress === 'number'
      ? (t.current_time ?? (t.progress * duration) / 100)
      : (t.progress?.time ?? t.current_time ?? 0),
  )
export const percent = (t: Title) =>
  Math.min(
    100,
    Math.max(
      0,
      typeof t.progress === 'number' ? t.progress : t.duration ? (100 * elapsed(t)) / t.duration : 0,
    ),
  )

export function successor(t: Title, queue?: Title[]): Title | undefined {
  // The backend resolves permission changes, gaps and season boundaries.
  if (queue) return queue[0]
  const next = t.next_episode
  if (t.type === 'episode' && next?.hash && next.hash !== t.hash) return { ...next, type: 'episode' }
}
export function remaining(time: number, duration: number) {
  if (!Number.isFinite(duration) || time < 0) return
  const seconds = Math.ceil(duration - time)
  if (seconds > 0 && seconds <= 20) return seconds
}
export function unique(list: (Title | undefined)[]) {
  const seen = new Set<string>()
  return list.filter((t): t is Title => !!t?.hash && !seen.has(t.hash) && !!seen.add(t.hash))
}
export function programme(feed: Feed, libraries: Library[]) {
  const channels = libraries.filter((l) => l.items.length)
  const { recommended, recently_added: recent, continue_watching: watching } = feed.rails
  const films = unique([feed.hero, ...recommended, ...recent].filter((t) => t?.backdrop)).slice(0, 5)
  const highlights = channels.map((l) => l.items.find((t) => t.backdrop) || l.items[0])
  const premiere = unique([
    films[0] || feed.hero,
    ...highlights.slice(0, 3),
    ...films.slice(1),
    ...recent,
    ...recommended,
    ...watching,
  ]).slice(0, 5)
  const mix = unique([0, 1, 2, 3].flatMap((i) => [recommended[i], ...channels.map((l) => l.items[i + 1])]))
  return { premiere, mix, channels }
}
export const moods = {
  world: 'Outro mundo',
  love: 'Um romance',
  road: 'Na estrada',
  edge: 'Sob tensão',
  laugh: 'Me faz rir',
  fear: 'Quero sustos',
}
