import { useState } from 'react'
import { ArrowUpRight, ChevronLeft, ChevronRight, Dices } from 'lucide-react'
import {
  display,
  image,
  listed,
  moods,
  percent,
  programme,
  unique,
  type Title,
  type Library,
  type Feed,
} from './catalog'
import { Art, Hero, Iris, Rail, message, translate, useCinema, useData } from './ui'

function Tickets({ items }: { items: Title[] }) {
  const { go, play, notify, api } = useCinema()
  const [index, setIndex] = useState(0)
  const item = items[index] || items[0]
  async function surprise() {
    try {
      const { pick } = await api.get<{ pick?: Title }>('/discovery/surprise/')
      if (pick) go({ page: 'Ficha', item: pick })
      else notify('Sem sugestões agora.')
    } catch (e) {
      notify(message(e))
    }
  }
  return (
    <div className="tickets">
      {item && (
        <div className="resume">
          <button onClick={() => play(item)}>
            <Art src={image(item)} />
            <small>Continue de onde parou</small>
            <strong>{display(item)}</strong>
            <div className="progress" style={{ width: percent(item) + '%' }} />
          </button>
          {items.length > 1 && (
            <div className="arrows">
              <button
                className="round"
                aria-label="Retomar anterior"
                onClick={() => setIndex((index + items.length - 1) % items.length)}
              >
                <ChevronLeft />
              </button>
              <small>
                {index + 1} / {items.length}
              </small>
              <button
                className="round"
                aria-label="Retomar próximo"
                onClick={() => setIndex((index + 1) % items.length)}
              >
                <ChevronRight />
              </button>
            </div>
          )}
        </div>
      )}
      <button className="ticket" onClick={() => go({ page: 'Explorar' })}>
        <Art src="art/lume.webp" />
        <small>Explorar</small>
        <strong>Fora da rota</strong>
        <ArrowUpRight />
      </button>
      <button className="ticket orange" onClick={() => go({ page: 'Astra' })}>
        <small>Astra</small>
        <strong>Escolha por tempo</strong>
        <ArrowUpRight />
        <div className="orbits" />
      </button>
      <button className="dice" onClick={surprise}>
        <Dices size={43} />
        Me surpreenda
      </button>
    </div>
  )
}
export function Moods() {
  const { go } = useCinema()
  return (
    <section>
      <h2>
        Qual é o clima de hoje?
        <button className="link" onClick={() => go({ page: 'Astra' })}>
          Escolher por tempo →
        </button>
      </h2>
      <div className="strip moods">
        {Object.entries(moods).map(([mood, label], i) => (
          <button
            key={mood}
            style={{
              backgroundPosition: (i % 2 ? '90%' : '10%') + ' ' + (i < 2 ? '0%' : i < 4 ? '50%' : '100%'),
            }}
            onClick={() => go({ page: 'Astra', mood })}
          >
            {label}
            <ArrowUpRight />
          </button>
        ))}
      </div>
    </section>
  )
}
function Billboard({
  name,
  items,
  hash,
  total,
}: {
  name: string
  items: Title[]
  hash: string
  total?: number
}) {
  const { go } = useCinema()
  if (!items.length) return null
  const year = items
    .map((t) => t.date)
    .filter(Boolean)
    .sort()[0]
    ?.slice(0, 4)
  return (
    <button className="billboard" onClick={() => go({ page: 'Acervo', label: name, hash })}>
      <div>
        <small>Coleção</small>
        <h3>{name}</h3>
        <p>
          {total ?? items.length} títulos{year ? ' · desde ' + year : ''}
        </p>
        Abrir a coleção →
      </div>
      <div>
        {unique(items)
          .slice(0, 5)
          .map((t) => (
            <Art key={t.hash} src={image(t)} />
          ))}
      </div>
    </button>
  )
}
export function Portals({ libraries }: { libraries: Library[] }) {
  const { go } = useCinema()
  return (
    <section>
      <div className="strip portals">
        {[{ hash: '', name: 'Filmes', cover: 'art/filmes.webp', items: [] }, ...libraries].map((l, i) => (
          <button
            className="portal"
            key={l.hash}
            onClick={() => go(i ? { page: 'Bibliotecas', library: l as Library } : { page: 'Filmes' })}
          >
            <Art
              src={
                image(l.items.slice(1).find((t) => t.backdrop) || l.items[0] || { hash: '' }) ||
                l.cover ||
                'art/filmes.webp'
              }
            />
            <small>{String(i + 1).padStart(2, '0')}</small>
            <strong>{translate(l.name)}</strong>
            <ArrowUpRight />
          </button>
        ))}
      </div>
    </section>
  )
}
export function Home() {
  const { api, go, revision } = useCinema()
  const [data, status] = useData(String(revision), async () => {
    const [feed, { libraries }] = await Promise.all([
      api.get<Feed>('/home/feed/'),
      api.get<{ libraries: Library[] }>('/discovery/libraries/'),
    ])
    return { feed, ...programme(feed, libraries) }
  })
  if (!data) return status
  const { feed, channels, premiere, mix } = data
  const coverage = feed.coverage?.overall
  return (
    <>
      <Hero items={premiere} />
      <Tickets items={feed.rails.continue_watching} />
      <Portals libraries={channels} />
      <Rail name="Entre mundos" items={mix} spotlight more={{ page: 'Bibliotecas' }} />
      <Rail
        name="Adicionados recentemente"
        items={feed.rails.recently_added}
        spotlight
        more={{ page: 'Filmes' }}
      />
      <Moods />
      <Rail name="Recomendados para você" items={feed.rails.recommended} />
      {channels.map((l) => (
        <Rail
          key={l.hash}
          name={translate(l.name)}
          items={l.items}
          more={{ page: 'Bibliotecas', library: l }}
        />
      ))}
      {feed.extra_rails?.map((g) =>
        g.id.startsWith('collection:') ? (
          <Billboard key={g.id} hash={g.id} name={translate(g.title)} items={g.items} total={g.total} />
        ) : (
          <Rail
            key={g.id}
            name={translate(g.title)}
            items={g.items}
            spotlight={['hidden_gems', 'genre_roulette'].includes(g.id)}
            more={{ page: 'Acervo', hash: g.id, label: translate(g.title) }}
          />
        ),
      )}
      {feed.rails.playlists?.map((l) => (
        <Billboard key={l.hash} name={l.name} items={listed(l)} hash={'collection:pl-' + l.hash} />
      ))}
      {coverage && (
        <button className="coverage" onClick={() => go({ page: 'Explorar' })}>
          <Iris size={62} />
          <div>
            <strong>Sua exploração</strong>
            <br />
            {coverage.seen} de {coverage.total} títulos explorados
          </div>
          <ArrowUpRight />
        </button>
      )}
    </>
  )
}
