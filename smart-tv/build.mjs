import { build } from 'esbuild'
import { Resvg } from '@resvg/resvg-js'
import { readFileSync as read, writeFileSync as write, cpSync, rmSync, mkdirSync } from 'node:fs'

const config = read('../apple-tv/Version.xcconfig', 'utf8')
const version = /^MARKETING_VERSION = (\d+\.\d+\.\d+)$/m.exec(config)[1]
const policy =
  "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' https: data:; connect-src https:; media-src https: blob:; object-src 'none'; base-uri 'none'"
const mark = read('../frontend/public/lume/j.svg', 'utf8')
const icon = (size) =>
  new Resvg(mark.replace('0 0 40 40', '-6 -6 52 52'), {
    background: '#0e0e0e',
    fitTo: { mode: 'width', value: size },
  })
    .render()
    .asPng()

// A classic script works in packaged file origins, including 2021 TV engines.
const result = await build({
  entryPoints: ['src/app.tsx', 'src/app.css'],
  outdir: 'dist',
  bundle: true,
  external: ['./art/*'],
  write: false,
  format: 'iife',
  target: 'chrome76',
  minify: true,
  legalComments: 'inline',
  define: { 'process.env.NODE_ENV': '"production"' },
})
for (const platform of ['Tizen', 'webOS']) {
  const dir = 'dist/' + platform
  rmSync(dir, { recursive: true, force: true })
  mkdirSync(dir, { recursive: true })
  for (const file of result.outputFiles) write(dir + '/' + file.path.split('/').pop(), file.contents)
  mkdirSync(dir + '/art')
  const art = [
    'lume.webp',
    'filmes.webp',
    'bodoni-moda-license.txt',
    'manrope-license.txt',
    'BodoniModa450-Italic.ttf',
    'BodoniModa500-Regular.ttf',
    ...[500, 600, 700, 800].map((n) => 'Manrope' + n + '-Regular.ttf'),
  ]
  for (const file of art) cpSync('../apple-tv/JohnFLIX/Artwork/' + file, dir + '/art/' + file)
  write(dir + '/art/j.svg', mark)
  for (const file of ['index.html', platform === 'Tizen' ? 'config.xml' : 'appinfo.json']) {
    write(
      dir + '/' + file,
      read('platforms/' + file, 'utf8')
        .replace('@VERSION@', version)
        .replace('@POLICY@', policy)
        .replace('@PLATFORM@', platform),
    )
  }
  write(dir + '/icon.png', icon(platform === 'Tizen' ? 117 : 80))
  if (platform === 'webOS') write(dir + '/large.png', icon(130))
  console.log(platform, version)
}
