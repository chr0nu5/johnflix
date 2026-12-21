// Both release payloads are exercised from file://, using only synthetic data.
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { readFileSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'
import { chromium } from 'playwright'

const folder = mkdtempSync(join(tmpdir(), 'johnflix-tv-'))
const sample = join(folder, 'sample.webm')
execFileSync('ffmpeg', [
  '-v',
  'error',
  '-f',
  'lavfi',
  '-i',
  'color=c=0x492515:s=160x90:r=4:d=62',
  '-c:v',
  'libvpx',
  '-f',
  'webm',
  sample,
])
const media = readFileSync(sample)
rmSync(folder, { recursive: true })
const origin = 'https://viewer.example.org'
const video = origin + '/sample.webm'
const film = {
  hash: 'film',
  type: 'movie',
  title: 'Mar aberto',
  description: 'Ao amanhecer, uma viajante segue a luz do farol até uma ilha distante.',
  genre: [{ name: 'Adventure' }],
  date: '2026-01-01',
  duration: 5400,
  tmdb_rating: 8.2,
  backdrop: origin + '/lume.webp',
  video,
}
const next = { hash: 'second', title: 'A volta', type: 'episode', media: video }
const pilot = {
  hash: 'first',
  title: 'Partida',
  type: 'episode',
  media: video,
  next_episode: next,
  progress: { time: 4 },
  duration: 62,
  subtitle: { url: origin + '/sample.vtt' },
}
const show = {
  hash: 'show',
  type: 'media',
  name: 'O farol',
  backdrop: origin + '/filmes.webp',
  preview_episode: pilot,
}
const titles = ['A ilha', 'Vento sul', 'Aurora', 'Sol'].map((title, n) => ({
  ...film,
  hash: 'extra' + n,
  title,
  backdrop: n % 2 ? film.backdrop : show.backdrop,
}))
const all = [film, show, ...titles]
const catalog = {
  '/home/feed/': {
    hero: film,
    rails: { recommended: [film, ...titles], recently_added: titles, continue_watching: [pilot] },
  },
  '/discovery/libraries/': { libraries: [{ hash: 'lib', name: 'TV Show', items: [show, ...titles] }] },
  '/discovery/session/': { items: [film] },
  '/discovery/collections/': [{ id: 'test', title: 'Marés', items: [film] }],
  '/screening/film/': film,
  '/screening/first/': pilot,
  '/movies/film/': film,
  '/movies/': [film, ...titles],
  '/media/show/seasons/': [{ number: 1 }],
  '/media/show/seasons/1/episodes/': [pilot, next],
  '/episodes/first/': pilot,
  '/episodes/second/': next,
  '/contents/lib/media/all/': [show],
  '/contents/lib/media/continue-watching/': [pilot],
  '/search/': [film],
  '/watchlist/': [film],
  '/user/playlists/': [{ hash: 'list', name: 'Domingo', movies: [film] }],
}
const browser = await chromium.launch()
try {
  for (const platform of ['Tizen', 'webOS']) {
    const page = await browser.newPage({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 0.5 })
    page.setDefaultTimeout(5000)
    const failures = [],
      writes = [],
      paths = []
    let renewals = 0
    page.on('pageerror', (e) => failures.push(e.message))
    page.on('console', (m) => {
      if (m.type() === 'error' && !m.text().includes('401')) failures.push(m.text().slice(0, 280))
    })
    if (platform === 'Tizen')
      await page.addInitScript(() => {
        window.keys = []
        window.tizen = { tvinputdevice: { registerKey: (k) => window.keys.push(k) } }
      })
    await page.route(origin + '/**', async (route) => {
      const req = route.request()
      const url = new URL(req.url())
      const path = url.pathname
      const headers = {
        'Access-Control-Allow-Origin': '*',
        'Access-Control-Allow-Headers': 'Authorization, Content-Type, X-Johnflix-TV',
        'Access-Control-Allow-Methods': 'GET, POST, OPTIONS',
      }
      if (req.method() === 'OPTIONS') return route.fulfill({ status: 204, headers })
      if (path.endsWith('.webp'))
        return route.fulfill({
          headers,
          body: readFileSync('dist/' + platform + '/art' + path),
          contentType: 'image/webp',
        })
      if (path === '/sample.vtt')
        return route.fulfill({
          headers,
          body: 'WEBVTT\n\n00:02.000 --> 00:20.000\nPartida',
          contentType: 'text/vtt',
        })
      if (path === '/sample.webm') {
        const start = Number((req.headers().range || '').match(/bytes=(\d+)/)?.[1] || 0)
        return route.fulfill({
          headers: {
            ...headers,
            'Accept-Ranges': 'bytes',
            'Content-Range': 'bytes ' + start + '-' + (media.length - 1) + '/' + media.length,
          },
          status: 206,
          body: media.subarray(start),
          contentType: 'video/webm',
        })
      }
      paths.push(path)
      const respond = (json, status = 200) => route.fulfill({ json, headers, status })
      if (req.headers().cookie || req.headers()['x-johnflix-tv'] !== '1') failures.push('request isolation')
      if (path === '/auth/login/') return respond({ access: 'expired', refresh: 'fixture' })
      if (path === '/auth/refresh/') {
        renewals++
        return respond({ access: 'renewed' })
      }
      if (req.headers().authorization !== 'Bearer renewed') return respond({}, 401)
      if (req.method() === 'POST') {
        const body = req.postDataJSON()
        writes.push({ path, ...body })
        if (path === '/cinema/room/')
          return respond(body.action === 'tv' ? { code: 'TEST', items: [] } : { items: [pilot] })
        return respond({ in_watchlist: true, ...body })
      }
      if (path === '/discovery/network/') {
        const center = all.find((t) => t.hash === url.searchParams.get('hash')) || film
        return respond({ center, neighbors: all.filter((t) => t !== center) })
      }
      if (!(path in catalog)) failures.push('unhandled ' + path)
      return respond(catalog[path] || [])
    })
    const active = (sel) => page.locator('.current ' + sel)
    const press = (key) => page.keyboard.press(key)
    const remote = (code) =>
      page.evaluate((keyCode) => document.dispatchEvent(new KeyboardEvent('keydown', { keyCode })), code)
    const back = () => remote(platform === 'Tizen' ? 10009 : 461)
    const shot = async (name) => {
      if (process.env.TV_SHOTS) {
        await page.waitForTimeout(600)
        await page.screenshot({ path: process.env.TV_SHOTS + '/' + platform + '-' + name + '.png' })
      }
    }
    try {
      await page.goto(pathToFileURL('dist/' + platform + '/index.html').href)
      await page.locator('input[name=server]').waitFor()
      await shot('login')
      if (platform === 'Tizen') assert.equal(await page.evaluate(() => window.keys.length), 6)
      await page.fill('[name=server]', 'https://bad.example.org/?unsafe')
      await page.fill('[name=username]', 'viewer')
      await page.fill('[name=password]', 'fixture')
      await page.click('button[type=submit]')
      await page.getByText('Use apenas', { exact: false }).waitFor()
      assert.equal(paths.length, 0)
      await page.fill('[name=server]', origin)
      await page.click('button[type=submit]')
      await active('.hero .primary').waitFor()
      assert.equal(renewals, 1)
      await shot('home')
      assert.equal(await active('.hero .primary').evaluate((b) => document.activeElement === b), true)
      await page.waitForFunction(() => document.querySelector('.current .preview')?.currentTime > 32)
      await active('.hero .primary').focus()
      await press('ArrowRight')
      await press('Enter')
      await active('[aria-label="Remover da lista"]').waitFor()
      await press('ArrowRight')
      await press('Enter')
      await active('.detail').waitFor()
      await active('[aria-label="Gostei"]').click()
      await active('[aria-label="Gostei"][aria-pressed=true]').waitFor()
      await shot('detail')
      await back()
      await active('.thumb[aria-label="O farol"]').click()
      await active('.card').first().waitFor()
      await active('.primary').click()
      await page.waitForFunction(() => document.querySelector('.player video')?.currentTime >= 4)
      await remote(19)
      await page.waitForFunction(() => document.querySelector('.player video')?.paused)
      await page.locator('.subtitle').waitFor()
      await press('ArrowUp')
      await page.locator('.subtitle').waitFor({ state: 'hidden' })
      await remote(417)
      await page.waitForFunction(() => document.querySelector('.player video').currentTime >= 14)
      await page.evaluate(() => {
        document.querySelector('.player video').currentTime = 55
      })
      await page.locator('.upnext').waitFor()
      await back()
      await page.locator('.upnext').waitFor({ state: 'hidden' })
      await remote(413)
      await active('.detail .primary').click()
      await page.waitForFunction(() => document.querySelector('.player video')?.currentTime >= 4)
      await page.evaluate(() => {
        document.querySelector('.player video').currentTime = 61.55
      })
      await page.getByRole('heading', { name: 'A volta' }).waitFor()
      await remote(413)
      await back()
      await page.click('nav [aria-label="Explorar"]')
      await active('.star.core').waitFor()
      await shot('orbit')
      await active('.star.core').focus()
      await press('ArrowRight')
      await press('Enter')
      await page.waitForFunction(() => document.querySelector('.current .core')?.textContent !== 'Mar aberto')
      await back()
      await page.click('nav [aria-label="Índice"]')
      await page.getByRole('dialog').getByText('Buscar').click()
      await active('input').fill('Mar')
      await active('.card').first().waitFor()
      for (const [name, selector] of [
        ['Filmes', '.hero'],
        ['Bibliotecas', '.portal'],
        ['Minha lista', '.card'],
        ['Mostras', '.card'],
        ['Minhas playlists', '.card'],
        ['Astra', '.grid .card'],
      ]) {
        await page.click('nav [aria-label="Índice"]')
        await page.getByRole('dialog').getByText(name, { exact: true }).click()
        await active(selector).first().waitFor()
      }
      await page.click('nav [aria-label="Perfil"]')
      await active('.line').getByText('Receber da Matinê').click()
      await page.getByText('Cancelar · TEST').waitFor()
      await page.getByText('Assistir · Partida').waitFor({ timeout: 9000 })
      await page.getByText('Assistir · Partida').click()
      await page.waitForFunction(() => document.querySelector('.player video')?.currentTime >= 4)
      await page.evaluate(() => {
        document.querySelector('.player video').currentTime = 61.55
      })
      await page.locator('.player').waitFor({ state: 'hidden' })
      assert.equal(paths.filter((path) => path === '/episodes/second/').length, 1)
      await page.getByText('Sair da conta').click()
      await page.locator('.login').waitFor()
      assert.ok(writes.some((w) => w.path === '/movies/progress/' && w.hash === 'first'))
      assert.ok(writes.some((w) => w.path === '/cinema/quality/' && w.client === platform))
      assert.ok(paths.includes('/episodes/second/'))
      assert.deepEqual(failures, [])
      console.log(
        platform,
        'passed · login, refresh, remote, watchlist, rating, series, seek, cancel, next, explore, search, pairing, logout',
      )
    } catch (e) {
      await shot('failed')
      console.error(
        platform,
        failures,
        paths.slice(-10),
        await page
          .locator('body')
          .innerText()
          .then((t) => t.slice(-320)),
      )
      throw e
    } finally {
      await page.close()
    }
  }
} finally {
  await browser.close()
}
