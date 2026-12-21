import type { Title } from './catalog'
import { clip, endpoint, id, pilot, series } from './catalog'

export type Query = Record<string, string>
type Body = Record<string, unknown>
type Tokens = { access: string; refresh: string }
export function server(value: string) {
  let url: URL
  try {
    url = new URL(value.trim())
  } catch {
    throw new Error('Informe o endereço HTTPS da API.')
  }
  if (url.protocol !== 'https:' || url.username || url.password || url.href !== url.origin + '/') {
    throw new Error('Use apenas https:// e o domínio da API.')
  }
  return url.origin
}

// Only a refresh token is retained, in the local application's storage. No
// password, catalog, user identity or playback URL is persisted on the device.
const sessionKey = 'johnflix.tv'
export class API {
  private access = ''
  private refresh = ''
  private renewal?: Promise<void>
  private remember = false
  private closed = false
  readonly origin: string
  constructor(
    address: string,
    private expired: () => void,
  ) {
    this.origin = server(address)
  }

  static restore(expired: () => void) {
    try {
      const stored = JSON.parse(localStorage.getItem(sessionKey) || 'null')
      if (stored?.refresh) {
        const api = new API(stored.origin, expired)
        api.remember = true
        api.refresh = stored.refresh
        return api
      }
    } catch {
      /* Storage may be unavailable on the device. */
    }
  }
  private save(tokens: Tokens) {
    if (this.closed || !tokens.access || !(tokens.refresh || this.refresh))
      throw new Error('Sessão inválida.')
    this.access = tokens.access
    this.refresh = tokens.refresh || this.refresh
    try {
      if (this.remember)
        localStorage.setItem(sessionKey, JSON.stringify({ origin: this.origin, refresh: this.refresh }))
      else localStorage.removeItem(sessionKey)
    } catch {
      this.remember = false
    }
  }
  logout() {
    if (this.closed) return
    this.closed = true
    this.refresh = this.access = ''
    try {
      localStorage.removeItem(sessionKey)
    } catch {
      /* in-memory session */
    }
    this.expired()
  }
  private async send(path: string, params: Query, body?: Body, token?: string) {
    if (this.closed || !/^\/[a-z]/.test(path)) throw new Error('Sessão encerrada.')
    const headers: Query = { 'X-Johnflix-TV': '1' }
    if (body) headers['Content-Type'] = 'application/json'
    if (token) headers.Authorization = 'Bearer ' + token
    const ctrl = new AbortController()
    const timer = setTimeout(() => ctrl.abort(), 20000)
    try {
      const query = new URLSearchParams(params).toString()
      const res = await fetch(this.origin + path + (query ? '?' + query : ''), {
        headers,
        method: body ? 'POST' : 'GET',
        body: body && JSON.stringify(body),
        credentials: 'omit',
        redirect: 'error',
        cache: 'no-store',
        signal: ctrl.signal,
      })
      const text = await res.text()
      return { status: res.status, ok: res.ok, data: res.ok && text ? JSON.parse(text) : undefined }
    } catch {
      throw new Error('Sem resposta da API. Confira o endereço e a conexão.')
    } finally {
      clearTimeout(timer)
    }
  }
  async login(username: string, password: string, remember: boolean) {
    const res = await this.send('/auth/login/', {}, { username, password })
    if (!res.ok)
      throw new Error(
        [400, 401, 403].includes(res.status) ? 'Confira seu usuário e senha.' : 'Não foi possível entrar.',
      )
    this.remember = remember
    this.save(res.data)
  }
  private renew() {
    if (!this.renewal)
      this.renewal = this.send('/auth/refresh/', {}, { refresh: this.refresh })
        .then((res) => {
          if ([400, 401, 403].includes(res.status)) this.logout()
          if (!res.ok) throw new Error('Não foi possível renovar a sessão.')
          this.save(res.data)
        })
        .finally(() => {
          this.renewal = undefined
        })
    return this.renewal
  }
  async get<T>(path: string, params: Query = {}, body?: Body): Promise<T> {
    if (!this.access) await this.renew()
    const token = this.access
    let res = await this.send(path, params, body, token)
    if (res.status === 401) {
      if (this.access === token) await this.renew()
      res = await this.send(path, params, body, this.access)
      if (res.status === 401) this.logout()
    }
    if (!res.ok || this.closed) throw new Error('Indisponível no momento. Tente novamente.')
    return res.data
  }
  post<T>(path: string, body: Body) {
    return this.get<T>(path, {}, body)
  }
  async playable(item: Title) {
    const pick = pilot(item)
    if (series(pick)) throw new Error('Selecione um episódio.')
    const data = await this.get<Title>('/' + endpoint(pick) + '/' + id(pick.hash) + '/')
    if (data.hash !== pick.hash || !clip(data)?.startsWith('https://')) throw new Error('Vídeo indisponível.')
    return { ...data, type: pick.type === 'episode' ? 'episode' : 'movie' }
  }
}
