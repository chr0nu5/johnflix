import { useEffect, useState } from 'react'
import { Compass, Info } from 'lucide-react'
import { display, id, image, results, series, type Network, type Page, type Title } from './catalog'
import { Art, Edition, Hero, Rail, translate, useCinema, useData } from './ui'

interface Season {
  number: number
  name?: string
  hidden?: boolean
}

function Seasons({ item, seasons }: { item: Title; seasons: Season[] }) {
  const { api } = useCinema()
  const [season, setSeason] = useState(seasons[0]?.number)
  const [episodes, status] = useData(String(season), async () => {
    if (season == null) return []
    const reply = await api.get<Page<Title>>('/media/' + id(item.hash) + '/seasons/' + season + '/episodes/')
    return results(reply).map((t) => ({ ...t, type: 'episode' }))
  })
  return (
    <>
      <Hero items={[item]} playable={episodes?.[0] || item} detail />
      <div className="strip">
        {seasons.map((s) => (
          <button
            className="pill"
            aria-pressed={s.number === season}
            key={s.number}
            onClick={() => setSeason(s.number)}
          >
            {s.name || 'Temporada ' + s.number}
          </button>
        ))}
      </div>
      {episodes ? <Rail name="Episódios" items={episodes} /> : status}
    </>
  )
}
export function Screening({ item }: { item: Title }) {
  const { api, revision } = useCinema()
  const [related] = useData(item.hash, () => api.get<Network>('/discovery/network/', { hash: item.hash }))
  const [detail, status] = useData(item.hash + revision, async () => {
    if (series(item)) {
      const seasons = results(await api.get<Page<Season>>('/media/' + id(item.hash) + '/seasons/'))
      return <Seasons item={item} seasons={seasons.filter((s) => !s.hidden)} />
    }
    const full = await api.get<Title>('/screening/' + id(item.hash) + '/')
    return <Hero items={[{ ...item, ...full }]} detail />
  })
  return (
    <>
      {detail || status}
      {!!related?.neighbors.length && <Rail name="Na mesma órbita" items={related.neighbors} />}
    </>
  )
}

const positions = [
  [912, 475],
  [465, 219],
  [912, 165],
  [1360, 219],
  [1542, 475],
  [1360, 733],
  [912, 783],
  [465, 733],
  [282, 475],
]
export function Explore({ hash }: { hash?: string }) {
  const { api, go, active } = useCinema()
  const [index, select] = useState(0)
  const [data, status] = useData(hash || '', () =>
    api.get<Network>('/discovery/network/', hash ? { hash } : {}),
  )
  useEffect(() => {
    if (data && active && !document.activeElement?.closest('.sky'))
      document.querySelector<HTMLElement>('.current .star.core')?.focus()
  }, [data, active])
  if (!data) return status
  if (!data.center) return <p>Sem conexões no momento.</p>
  const stars = [data.center, ...data.neighbors.slice(0, 8)]
  const current = stars[index] || data.center
  const open = () => go({ page: 'Ficha', item: current })
  return (
    <div className="sky">
      <Art src={image(data.center)} />
      <svg width="1824" height="890" aria-hidden>
        {[1, 0.72, 0.4].map((n) => (
          <ellipse key={n} cx="912" cy="475" rx={635 * n} ry={310 * n} />
        ))}
        {stars.map((t, n) => (
          <line
            className={index === n ? 'lit' : ''}
            key={t.hash}
            x1="912"
            y1="475"
            x2={positions[n][0]}
            y2={positions[n][1]}
          />
        ))}
      </svg>
      <Edition>Fora da rota</Edition>
      {stars.map((t, n) => (
        <button
          data-start={n ? undefined : true}
          key={t.hash}
          style={{ left: positions[n][0], top: positions[n][1] }}
          className={n ? 'star' : 'star core'}
          onFocus={() => select(n)}
          onClick={() => (n ? go({ page: 'Explorar', hash: t.hash }) : open())}
        >
          <Art src={image(t)} />
          <strong>{display(t)}</strong>
        </button>
      ))}
      <div className="starbar">
        <div>
          <h2>{display(current)}</h2>
          <p>
            {current.connections?.map(translate).join('  ·  ') || 'Escolha uma conexão para mudar de órbita.'}
          </p>
        </div>
        {index !== 0 && (
          <button className="pill" onClick={() => go({ page: 'Explorar', hash: current.hash })}>
            <Compass />
            Explorar
          </button>
        )}
        <button className="primary" onClick={open}>
          <Info />
          Ver ficha
        </button>
      </div>
    </div>
  )
}
