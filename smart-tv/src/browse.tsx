import { useEffect, useState } from 'react'
import { Check, Plus, Search, Tv } from 'lucide-react'
import {
  display,
  hasMore,
  id,
  listed,
  moods,
  results,
  series,
  unique,
  type Collection,
  type Library,
  type Page,
  type Playlist,
  type Title,
} from './catalog'
import { Card, Hero, Rail, message, translate, useCinema, useData } from './ui'
import { Moods, Portals } from './home'
import type { Query } from './api'

function Grid({ items }: { items: Title[] }) {
  return items.length ? (
    <div className="grid">
      {items.map((t) => (
        <Card t={t} key={t.hash} />
      ))}
    </div>
  ) : (
    <p>Nenhum título encontrado.</p>
  )
}
function Batch({ path, query }: { path: string; query: Query }) {
  const { api } = useCinema()
  const [items, setItems] = useState<Title[]>([])
  const [page, setPage] = useState(1)
  const [data, status] = useData(String(page), () =>
    api.get<Page<Title>>(path, { ...query, page: String(page) }),
  )
  const all = data ? unique([...items, ...results(data)]) : items
  return (
    <>
      {(data || items.length > 0) && <Grid items={all} />}
      {!data
        ? status
        : hasMore(data) && (
            <button
              className="pill"
              onClick={() => {
                setItems(all)
                setPage(page + 1)
              }}
            >
              Carregar mais
            </button>
          )}
    </>
  )
}
export function Results({ path, query = {} }: { path: string; query?: Query }) {
  const { revision } = useCinema()
  return <Batch key={path + JSON.stringify(query) + revision} path={path} query={query} />
}
function Pills({ values, value, set }: { values: Query; value: string; set: (v: string) => void }) {
  return (
    <div className="filters">
      {Object.entries(values).map(([v, label]) => (
        <button className="pill" key={v} aria-pressed={v === value} onClick={() => set(v)}>
          {label}
        </button>
      ))}
    </div>
  )
}
export function Browse({ library }: { library?: Library }) {
  const { api, go } = useCinema()
  const [order, setOrder] = useState('-created_date')
  const [titles, status] = useData('picks', async () => {
    if (library) {
      const data = await api.get<{ libraries: Library[] }>('/discovery/libraries/', { library: library.hash })
      return (data.libraries[0]?.items || library.items).slice(0, 5)
    }
    return unique(
      results(await api.get<Page<Title>>('/movies/', { ordering: '-views', page_size: '14' })),
    ).slice(0, 5)
  })
  const base = library ? '/contents/' + id(library.hash) + '/media/' : ''
  const [watching] = useData(base, async () =>
    library ? results(await api.get<Page<Title>>(base + 'continue-watching/')) : [],
  )
  const name = translate(library?.name || 'Filmes')
  return (
    <>
      {!titles ? status : titles.length ? <Hero items={titles} label={name} /> : <h3>{name}</h3>}
      <div className="line">
        <Pills
          values={{
            '-created_date': 'Recentes',
            title: 'Título A–Z',
            ...(!library ? { '-views': 'Mais vistos' } : {}),
          }}
          value={order}
          set={setOrder}
        />
        <button className="pill" onClick={() => go({ page: 'Buscar' })}>
          <Search />
          Buscar
        </button>
      </div>
      {!!watching?.length && <Rail name="Continue assistindo" items={watching} />}
      <Results path={library ? base + 'all/' : '/movies/'} query={{ ordering: order }} />
    </>
  )
}
export function Watchlist() {
  const [filter, set] = useState('')
  return (
    <>
      <h3>Minha lista</h3>
      <Pills
        values={{
          '': 'Tudo',
          movie: 'Filmes',
          media: 'Séries',
          episode: 'Episódios',
          favorites: 'Favoritos',
        }}
        value={filter}
        set={set}
      />
      <Results
        path={filter === 'favorites' ? '/favorites/' : '/watchlist/'}
        query={filter && filter !== 'favorites' ? { type: filter } : {}}
      />
    </>
  )
}
export function Shelves({ page }: { page: 'Bibliotecas' | 'Mostras' | 'Minhas playlists' }) {
  const { api, revision } = useCinema()
  const [shelves, status] = useData(page + revision, async () => {
    if (page === 'Bibliotecas') {
      const { libraries } = await api.get<{ libraries: Library[] }>('/discovery/libraries/')
      return (
        <>
          <Portals libraries={libraries} />
          {libraries.map((l) => (
            <Rail key={l.hash} name={translate(l.name)} items={l.items} more={{ page, library: l }} />
          ))}
        </>
      )
    }
    if (page === 'Mostras') {
      const collections = results(await api.get<Page<Collection>>('/discovery/collections/'))
      return collections.map((g) => (
        <Rail
          key={g.id}
          name={translate(g.title)}
          items={g.items}
          spotlight
          more={{ page: 'Acervo', hash: g.id, label: translate(g.title) }}
        />
      ))
    }
    const lists = await api.get<Playlist[]>('/user/playlists/')
    return lists.map((p) => <Rail key={p.hash} name={p.name} items={listed(p)} spotlight />)
  })
  return (
    <>
      <h3>{page}</h3>
      {Array.isArray(shelves) && !shelves.length ? <p>Nada por aqui ainda.</p> : shelves || status}
    </>
  )
}
export function PlaylistEditor({ item }: { item: Title }) {
  const { api, back, notify } = useCinema()
  const [name, setName] = useState('')
  const [pending, setPending] = useState(false)
  const [lists, status] = useData('lists', () => api.get<Playlist[]>('/user/playlists/'))
  async function change(target?: Playlist, remove = false) {
    if (pending || (!target && !name.trim())) return
    setPending(true)
    try {
      const list = target || (await api.post<Playlist>('/user/playlists/', { name: name.trim() }))
      const kind = series(item) ? 'media' : 'movie'
      await api.post(
        '/user/playlists/' + id(list.hash) + '/' + (remove ? 'remove' : 'add') + '-' + kind + '/',
        { [kind + '_hash']: item.hash },
      )
      notify(remove ? 'Removido de ' + list.name : 'Adicionado a ' + list.name)
      back()
    } catch (e) {
      notify(message(e))
      setPending(false)
    }
  }
  return (
    <>
      <h3>Adicionar à playlist</h3>
      <p>{display(item)}</p>
      <form
        className="line"
        onSubmit={(e) => {
          e.preventDefault()
          change()
        }}
      >
        <input
          value={name}
          maxLength={100}
          placeholder="Nome da playlist"
          onChange={(e) => setName(e.target.value)}
        />
        <button className="pill">
          <Plus />
          Criar e adicionar
        </button>
      </form>
      <div className="filters">
        {lists
          ? lists.map((list) => {
              const has = listed(list).some((t) => t.hash === item.hash)
              return (
                <button className="pill" key={list.hash} aria-pressed={has} onClick={() => change(list, has)}>
                  {has && <Check />}
                  {list.name}
                </button>
              )
            })
          : status}
      </div>
    </>
  )
}
export function Find() {
  const [term, set] = useState('')
  const [search, update] = useState('')
  useEffect(() => {
    const timer = setTimeout(() => update(term.trim()), 300)
    return () => clearTimeout(timer)
  }, [term])
  return (
    <>
      <h3>Buscar</h3>
      <input
        data-start
        type="search"
        value={term}
        placeholder="Filmes, séries, episódios…"
        onChange={(e) => set(e.target.value)}
      />
      {search ? <Results path="/search/" query={{ q: search }} /> : <Moods />}
    </>
  )
}

interface Room {
  code?: string
  items: Title[]
}
export function Receiver() {
  const { api, active, play, notify } = useCinema()
  const [code, setCode] = useState('')
  const [items, setItems] = useState<Title[]>([])
  const [busy, setBusy] = useState(false)
  const room = (action: string) => api.post<Room>('/cinema/room/', { action, ...(code ? { code } : {}) })
  useEffect(() => {
    if (!active || !code || items.length) return
    let closed = false
    const poll = async () => {
      try {
        const res = await room('poll')
        if (!closed && res.items?.length) setItems(res.items)
        else if (!closed) timer = setTimeout(poll, 4000)
      } catch {
        if (!closed) {
          setCode('')
          notify('Código expirado ou indisponível.')
        }
      }
    }
    let timer = setTimeout(poll, 4000)
    return () => {
      closed = true
      clearTimeout(timer)
    }
  }, [code, active, items])
  async function transfer() {
    if (busy) return
    setBusy(true)
    try {
      if (!code) setCode((await room('tv')).code || '')
      else {
        const reply = await room('accept')
        if (reply.items.length) play(reply.items[0], reply.items.slice(1))
        setItems([])
        setCode('')
      }
    } catch (e) {
      notify(message(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="line">
      {(!code || !!items.length) && (
        <button className="pill" onClick={transfer}>
          <Tv />
          {code ? 'Assistir · ' + items.map(display).join(' + ') : 'Receber da Matinê'}
        </button>
      )}
      {code && (
        <>
          <button
            className="pill"
            onClick={() => {
              setCode('')
              setItems([])
            }}
          >
            Cancelar · {code}
          </button>
          <small>Matinê na web / mesma conta · 10 min</small>
        </>
      )}
    </div>
  )
}
export function Astra({ initial = '' }: { initial?: string }) {
  const { api } = useCinema()
  const [mood, setMood] = useState(initial)
  const [kind, setKind] = useState('movie')
  const [minutes, setMinutes] = useState('90')
  const [unseen, setUnseen] = useState(true)
  const [q, search] = useState('')
  const query = { mood, kind, minutes, unseen: String(unseen), q }
  const [data, status] = useData(
    JSON.stringify(query),
    () => api.get<{ items: Title[] }>('/discovery/session/', query),
    250,
  )
  return (
    <>
      <h3>Astra</h3>
      <input value={q} placeholder="O que você quer ver hoje?" onChange={(e) => search(e.target.value)} />
      <div className="line">
        <Pills values={{ movie: 'Filmes', episode: 'Episódios' }} value={kind} set={setKind} />
        <Pills
          values={{ 30: '30 min', 60: '60 min', 90: '90 min', 120: '120 min', 0: 'Sem limite' }}
          value={minutes}
          set={setMinutes}
        />
        <button className="pill" aria-pressed={unseen} onClick={() => setUnseen(!unseen)}>
          Só inéditos
        </button>
      </div>
      <Pills values={{ '': 'Todo clima', ...moods }} value={mood} set={setMood} />
      <Receiver />
      {data ? <Grid items={data.items} /> : status}
    </>
  )
}
