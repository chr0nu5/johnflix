import { useEffect, useLayoutEffect, useRef, useState, type FormEvent } from 'react'
import { createRoot } from 'react-dom/client'
import {
  ArrowRight,
  Bookmark,
  Check,
  Clapperboard,
  Compass,
  House,
  Layers,
  ListVideo,
  Search,
  SquareStack,
  Sun,
  UserRound,
} from 'lucide-react'
import { API } from './api'
import { id, type Title } from './catalog'
import { exit, focusFirst, install, key, move, platform } from './remote'
import { Iris, Logo, Session, message, useCinema, type Route, type Section } from './ui'
import { Home } from './home'
import { Astra, Browse, Find, PlaylistEditor, Receiver, Results, Shelves, Watchlist } from './browse'
import { Explore, Screening } from './screening'
import { Player, type Screening as ScreeningQueue } from './player'

const sections = {
  Hoje: House,
  Explorar: Compass,
  Filmes: Clapperboard,
  Mostras: Layers,
  'Minha lista': Bookmark,
  'Minhas playlists': ListVideo,
  Bibliotecas: SquareStack,
  Buscar: Search,
  Astra: Sun,
  Perfil: UserRound,
}
const names = Object.keys(sections) as Section[]
function Login({ enter, logout }: { enter: (api: API) => void; logout: () => void }) {
  const [error, fail] = useState('')
  const [busy, wait] = useState(false)
  const [remember, toggle] = useState(false)
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (busy) return
    wait(true)
    fail('')
    try {
      const values = new FormData(e.currentTarget)
      const api = new API(String(values.get('server')), logout)
      await api.login(String(values.get('username')).trim(), String(values.get('password')), remember)
      enter(api)
    } catch (e) {
      fail(message(e))
      wait(false)
    }
  }
  return (
    <div className="login">
      <form onSubmit={submit} autoComplete="off">
        <Logo />
        <h1>
          A sessão
          <br />é <i>sua.</i>
        </h1>
        <label>
          Servidor
          <input
            data-start
            required
            type="url"
            name="server"
            placeholder="https://api.exemplo.org"
            autoCapitalize="off"
            spellCheck={false}
          />
        </label>
        <label>
          Usuário ou e-mail
          <input required name="username" autoCapitalize="off" spellCheck={false} />
        </label>
        <label>
          Senha
          <input required name="password" type="password" />
        </label>
        <button className="remember" type="button" aria-pressed={remember} onClick={() => toggle(!remember)}>
          <span>{remember && <Check />}</span>Manter a sessão nesta TV
        </button>
        <button className="primary" type="submit">
          {busy ? 'Entrando…' : 'Entrar'}
          <ArrowRight />
        </button>
        <div className="error" role="alert">
          {error}
        </div>
      </form>
      <aside>
        <Iris size={720} />
      </aside>
    </div>
  )
}
function Spine({ menu, section }: { menu: () => void; section: string }) {
  const { go } = useCinema()
  const button = (page: Section) => {
    const Icon = sections[page]
    return (
      <button
        key={page}
        aria-label={page}
        className={section === page ? 'selected' : ''}
        onClick={() => go({ page })}
      >
        <Icon size={29} />
        <span>{page}</span>
      </button>
    )
  }
  return (
    <nav>
      <button aria-label="Índice" onClick={menu}>
        <div className="menuicon" />
      </button>
      <div>{names.slice(0, 6).map(button)}</div>
      {button('Perfil')}
    </nav>
  )
}
function Mast() {
  const { go } = useCinema()
  return (
    <header>
      <Logo />
      {(['Filmes', 'Bibliotecas', 'Mostras'] as const).map((page) => (
        <button key={page} onClick={() => go({ page })}>
          {page}
        </button>
      ))}
      <button onClick={() => go({ page: 'Buscar' })}>
        <Search />
        Buscar
      </button>
      <button onClick={() => go({ page: 'Astra' })}>
        <Iris size={35} />
        Astra
      </button>
    </header>
  )
}
function Profile() {
  const { previews, togglePreview, sound, toggleSound, api } = useCinema()
  return (
    <>
      <h3>Perfil</h3>
      <p>
        {platform} · {api.origin}
      </p>
      <div className="line">
        <button className="pill" onClick={togglePreview}>
          {previews ? 'Prévias ativadas' : 'Prévias pausadas'}
        </button>
        <button className="pill" onClick={toggleSound}>
          {sound ? 'Som ativado' : 'Som desativado'}
        </button>
      </div>
      <Receiver />
      <button className="pill" onClick={() => api.logout()}>
        Sair da conta
      </button>
    </>
  )
}
function Content({ route: r }: { route: Route }) {
  switch (r.page) {
    case 'Hoje':
      return <Home />
    case 'Filmes':
      return <Browse />
    case 'Bibliotecas':
      return r.library ? <Browse library={r.library} /> : <Shelves page={r.page} />
    case 'Mostras':
    case 'Minhas playlists':
      return <Shelves page={r.page} />
    case 'Minha lista':
      return <Watchlist />
    case 'Buscar':
      return <Find />
    case 'Astra':
      return <Astra initial={r.mood} />
    case 'Perfil':
      return <Profile />
    case 'Ficha':
      return <Screening item={r.item} />
    case 'Playlist':
      return <PlaylistEditor item={r.item} />
    case 'Explorar':
      return <Explore hash={r.hash} />
    case 'Acervo':
      return (
        <>
          <h3>{r.label}</h3>
          <Results path={'/browse/' + id(r.hash) + '/'} />
        </>
      )
  }
}
interface Entry {
  route: Route
  serial: number
  last?: HTMLElement
}
function App() {
  const logout = () => {
    setApi(undefined)
    setSaved({})
    setStack([home])
    setSound(false)
    screening(undefined)
    setOverlay('')
    show('')
  }
  const [api, setApi] = useState(() => API.restore(logout))
  const [stack, setStack] = useState<Entry[]>([home])
  const current = stack[stack.length - 1]
  const [saved, setSaved] = useState<Record<string, boolean>>({})
  const [previews, setPreviews] = useState(true)
  const [sound, setSound] = useState(false)
  const [hidden, suspend] = useState(document.hidden)
  const [screen, screening] = useState<ScreeningQueue>()
  const [overlay, setOverlay] = useState<'menu' | 'exit' | ''>('')
  const [notice, show] = useState('')
  const [revision, refresh] = useState(0)
  const serial = useRef(0)
  function remember() {
    if (!overlay && !screen && document.activeElement instanceof HTMLElement)
      current.last = document.activeElement
  }
  function go(route: Route) {
    remember()
    setOverlay('')
    const entry = { route, serial: ++serial.current }
    // Retain the last screens' native scroll offsets and focused element.
    setStack(route.page === 'Hoje' ? [entry] : [stack[0], ...stack.slice(1).slice(-18), entry])
  }
  function back() {
    if (overlay) return setOverlay('')
    if (stack.length === 1) {
      remember()
      setOverlay('exit')
      return
    }
    setStack(stack.slice(0, -1))
    if (current.route.page === 'Playlist' || stack[stack.length - 2]?.route.page === 'Minha lista')
      refresh((n) => n + 1)
  }
  function play(item: Title, queue?: Title[]) {
    remember()
    screening({ item, queue })
  }
  function stop() {
    screening(undefined)
    refresh((n) => n + 1)
  }
  useEffect(() => {
    const visibility = () => suspend(document.hidden)
    document.addEventListener('visibilitychange', visibility)
    return () => document.removeEventListener('visibilitychange', visibility)
  }, [])
  useEffect(() => {
    const timer = setTimeout(() => show(''), 3200)
    return () => clearTimeout(timer)
  }, [notice])
  useLayoutEffect(() => {
    if (screen) return
    const scope =
      document.querySelector('[role=dialog]') || document.querySelector('.page.current') || document
    if (!overlay && current.last?.isConnected) current.last.focus({ preventScroll: true })
    else focusFirst(scope)
  }, [current, overlay, screen, api])
  useEffect(() => {
    function remote(e: KeyboardEvent) {
      if (screen) return
      const command = key(e)
      const field = e.target instanceof HTMLInputElement
      if (field && ['ArrowLeft', 'ArrowRight'].includes(command)) return
      if (command === 'back') {
        e.preventDefault()
        if (!e.repeat) back()
      } else if (command.startsWith('Arrow')) {
        e.preventDefault()
        move(command)
      } else if (command === 'Enter' && !field) {
        e.preventDefault()
        if (!e.repeat) (document.activeElement as HTMLElement)?.click()
      } else if (['play', 'toggle'].includes(command) && !overlay) {
        e.preventDefault()
        document.querySelector<HTMLElement>('.page.current .actions .primary')?.click()
      }
    }
    document.addEventListener('keydown', remote)
    return () => document.removeEventListener('keydown', remote)
  })
  const base = {
    api: api!,
    go,
    back,
    play,
    notify: show,
    saved,
    save: (t: Title, value: boolean) => {
      setSaved((prev) => ({ ...prev, [t.hash]: value }))
      show(value ? 'Na sua lista' : 'Removido da sua lista')
    },
    previews,
    sound,
    togglePreview: () => setPreviews(!previews),
    toggleSound: () => setSound(!sound),
    revision,
    active: false,
  }
  return (
    <Session.Provider value={base}>
      {!api ? (
        <Login enter={setApi} logout={logout} />
      ) : (
        <>
          <Spine
            section={current.route.page}
            menu={() => {
              remember()
              setOverlay('menu')
            }}
          />
          {stack.slice(-4).map((entry) => {
            const top = entry === current
            const { page } = entry.route
            const full = page === 'Ficha' || page === 'Explorar'
            return (
              <Session.Provider
                key={entry.serial}
                value={{ ...base, active: top && !screen && !hidden && !overlay }}
              >
                <div className={'page' + (top ? ' current' : '') + (full ? ' full' : '')}>
                  {!full && <Mast />}
                  <Content route={entry.route} />
                </div>
              </Session.Provider>
            )
          })}
          {screen && <Player key={screen.item.hash} screening={screen} close={stop} />}
        </>
      )}
      {notice && <div role="status">{notice}</div>}
      {overlay && (
        <div className="overlay" role="dialog">
          {overlay === 'menu' ? (
            <div className="index">
              <Logo />
              {names.map((page) => {
                const Icon = sections[page]
                return (
                  <button key={page} onClick={() => go({ page })}>
                    <Icon />
                    {page}
                  </button>
                )
              })}
            </div>
          ) : (
            <div className="confirm">
              <h2>Fechar o JohnFLIX?</h2>
              <div className="line">
                <button className="primary" onClick={back}>
                  Continuar aqui
                </button>
                <button className="pill" onClick={exit}>
                  Fechar
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </Session.Provider>
  )
}
const home: Entry = { route: { page: 'Hoje' }, serial: 0 }
install()
createRoot(document.getElementById('tv')!).render(<App />)
