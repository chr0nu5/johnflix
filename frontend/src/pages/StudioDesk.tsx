import { useEffect, useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router";
import {
  Activity,
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  Check,
  ChevronLeft,
  ChevronRight,
  Clapperboard,
  FileClock,
  Film,
  LibraryBig,
  ListVideo,
  MonitorPlay,
  Palette,
  Plus,
  RefreshCw,
  Search,
  Tags,
  X,
} from "lucide-react";
import { apiClient } from "../lib/api";
import { isHiddenMode } from "../lib/hidden";
import { useCopy } from "../components/Lume";

const sections = {
  movie: ["Filmes", "Films", Film],
  library: ["Bibliotecas", "Libraries", LibraryBig],
  series: ["Séries", "Series", MonitorPlay],
  season: ["Temporadas", "Seasons", Clapperboard],
  episode: ["Episódios", "Episodes", ListVideo],
  gallery: ["Galerias", "Galleries", Palette],
  playlist: ["Playlists públicas", "Public playlists", ListVideo],
  genre: ["Gêneros", "Genres", Tags],
  tag: ["Pessoas e tags", "People and tags", Tags],
} as const;
type Section = keyof typeof sections;
type Row = {
  hash: string;
  title: string;
  cover: string;
  date?: string;
  subtitle_text?: string;
  format?: string;
  duration?: number;
  width?: number;
  height?: number;
  storyboard?: boolean;
};
type Values = Record<string, string | string[] | number | boolean | null>;
type Shape = {
  schema: { key: string; type: string; required: boolean; nullable: boolean }[];
  relations: Record<string, Section>;
  parent?: Section;
};
type Page = Shape & {
  counts: Record<string, number>;
  items: Row[];
  more: boolean;
};
type Detail = Shape &
  Row & {
    fields: Values;
    names: Record<string, string>;
    version: string;
    history: { id: number; created: string }[];
    photos?: string[];
    audio?: { language: string; label: string }[];
    still?: string;
  };
type Ops = {
  transcription: {tracks:number;seconds:number|null};
  counts: Record<Section, number>;
  auto: boolean;
  consume: boolean;
  configured: boolean;
  usage: {
    model: string;
    requests: number;
    estimated_usd: number;
    pending_usd: number;
    limit_usd: number;
    tokens: number;
    month: string;
  };
  imports: {
    id: number;
    state: string;
    filename: string;
    title_key: string;
    video_size: string;
    byte_count: number;
    remote_bytes: number;
    updated: string;
  }[];
  pending: { count: number; items: string[] } | null;
  metrics: {
    client: string;
    media_format: string;
    p95: number | null;
    count: number;
    errors: number;
    watched: number;
    stalled: number;
  }[];
  discovery: { surface: string; started: number; kept: number }[];
};
const ptLabels: Record<string, string> = {
  title: "Título",
  name: "Nome",
  tagline: "Frase de destaque",
  date: "Data",
  tmdb_rating: "Nota TMDB",
  tmdb_votes: "Votos",
  original_language: "Idioma original",
  description: "Descrição",
  keywords: "Palavras-chave",
  bypass_metadata: "Preservar edição manual",
  number: "Número",
  order: "Ordem",
  featured: "Em destaque",
  cover_credit: "Crédito da imagem",
  status: "Situação",
  genre: "Gêneros",
  tag: "Pessoas e tags",
  series: "Séries",
  movies: "Filmes",
  total: "Todos",
  art: "Sem capa",
  summary: "Sem sinopse",
  rating: "Sem nota",
  media: "Mídia pendente",
  preview: "Sem miniaturas",
  subtitles: "Sem legenda",
};
const states: Record<string, string> = {
  imported: "Importado · entrada removida",
  duplicate: "Duplicado confirmado",
  kept: "Original mantido",
  failed: "Falhou",
  processing: "Processando",
  uploading: "Enviando",
  verified: "Verificado",
  unconfirmed: "Aguardando verificação",
  skipped: "Adiado",
};
const api = (kind: string) => "/studio/catalog/" + kind + "/";
const post = <T,>(url: string, body: object) =>
  apiClient.post<T>(url, { ...body, hidden: isHiddenMode() });
function usePause(value: string) {
  const [s, set] = useState(value);
  useEffect(() => {
    const id = setTimeout(() => set(value), 240);
    return () => clearTimeout(id);
  }, [value]);
  return s;
}
function thumb(row: Row) {
  return row.cover ? (
    <img
      loading="lazy"
      src={row.cover}
      alt=""
      onError={(e) => {
        e.currentTarget.style.visibility = "hidden";
      }}
    />
  ) : (
    <Film size={20} aria-hidden="true" />
  );
}
function Lookup({ kind, onPick }: { kind: Section; onPick: (r: Row) => void }) {
  const t = useCopy(),
    [text, set] = useState(""),
    q = usePause(text);
  const { data } = useQuery({
    queryKey: ["pick", kind, q, isHiddenMode()],
    queryFn: () => apiClient.get<Page>(api(kind), { q, sort: "name" }),
    enabled: q.trim().length >= 1,
  });
  return (
    <div className="st-lookup">
      <input
        type="search"
        value={text}
        placeholder={t("Buscar e vincular…", "Find and link…")}
        onChange={(e) => set(e.target.value)}
      />
      {data && text && (
        <div>
          {data.items.slice(0, 7).map((r) => (
            <button
              key={r.hash}
              type="button"
              onClick={() => {
                set("");
                onPick(r);
              }}
            >
              {r.title} {r.subtitle_text || r.date?.slice(0, 4)}{" "}
              <Plus size={14} />
            </button>
          ))}
          {!data.items.length && t("Sem correspondências", "No matches")}
        </div>
      )}
    </div>
  );
}
function Form({
  kind,
  info,
  item,
  back,
}: {
  kind: Section;
  info: Shape;
  item?: Detail;
  back: (key?: string) => void;
}) {
  const t = useCopy(),
    client = useQueryClient();
  const [fields, set] = useState<Values>({ ...item?.fields }),
    [parent, pick] = useState<Row>(),
    [names, name] = useState({ ...item?.names }),
    [verify, setVerify] = useState("");
  const update = (key: string, v: Values[string]) =>
    set((old) => ({ ...old, [key]: v }));
  const save = useMutation({
    mutationFn: (restore?: number) =>
      post<Detail>(api(kind) + (item ? item.hash + "/" : ""), {
        version: item?.version,
        fields,
        parent: parent?.hash,
        restore,
      }),
    onSuccess: (v) => {
      client.setQueryData(["catalogue-edit", kind, v.hash, isHiddenMode()], v);
      void client.invalidateQueries();
      back(v.hash);
    },
  });
  const label = (k: string) => t(ptLabels[k] || k, k.replaceAll("_", " "));
  const child = (
    { library: "series", series: "season", season: "episode" } as Record<
      string,
      Section
    >
  )[kind];
  async function check() {
    if (!item) return;
    setVerify("…");
    try {
      const v = await post<{ status: string; bytes?: number }>(
        api(kind) + item.hash + "/verify/",
        {},
      );
      const msg: Record<string, string> = {
        verified: t("Objeto confirmado", "Object confirmed"),
        verified_hls: t(
          "Playlists e segmentos confirmados",
          "Playlists and segments confirmed",
        ),
        missing: t("Arquivo ausente", "Missing media"),
        unconfigured: t(
          "Storage desativado nesta instalação",
          "Storage not configured here",
        ),
        unconfirmed: t("Não foi possível confirmar", "Could not verify"),
      };
      setVerify(
        (msg[v.status] || v.status) +
          (v.bytes ? " · " + Math.round(v.bytes / 1048576) + " MB" : ""),
      );
    } catch {
      setVerify(t("Erro ao verificar", "Check failed"));
    }
  }
  return (
    <div className="st-editor">
      <aside>
        {item && <div className="st-cover">{thumb(item)}</div>}
        {item && (
          <>
            <h3>{item.title}</h3>
            <small>{item.subtitle_text || item.date}</small>
          </>
        )}
        {item?.format && (
          <>
            <div className="st-meta">
              {item.format} · {item.width} × {item.height} ·{" "}
              {Math.ceil((item.duration || 0) / 60)} min
            </div>
            <small>{item.audio?.map((a) => a.label).join(" · ")}</small>
            <Link
              className="lf-action"
              to={(kind === "episode" ? "/player/" : "/filme/") + item.hash}
            >
              {t("Abrir ficha", "Open details")} <ArrowUpRight size={16} />
            </Link>
            <button type="button" onClick={check} className="lf-action">
              {t("Conferir armazenamento", "Verify storage")}
            </button>
            <output>{verify}</output>
            {item.still && (
              <img src={item.still} alt={t("Miniaturas", "Thumbnails")} />
            )}
          </>
        )}
        {kind === "movie" && item && (
          <Link
            className="lf-action"
            to={"/studio/" + item.hash + "?kind=movie&key=" + item.hash}
          >
            {t("Enriquecer com TMDB", "Enrich via TMDB")}{" "}
            <ArrowUpRight size={16} />
          </Link>
        )}
        {item && child && (
          <Link
            className="lf-action"
            to={"/studio?kind=" + child + "&parent=" + item.hash}
          >
            {t("Abrir", "Open")} {t(sections[child][0], sections[child][1])} →
          </Link>
        )}
        {item?.photos && (
          <div className="st-gallery">
            {item.photos.map((src) => (
              <img key={src} alt="" loading="lazy" src={src} />
            ))}
          </div>
        )}
      </aside>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate(undefined);
        }}
        className="st-fields"
      >
        {!item && info.parent && (
          <div className="wide">
            {label(info.parent)} · {parent?.title}
            <Lookup kind={info.parent} onPick={pick} />
          </div>
        )}
        {info.schema.map((f) => (
          <label
            key={f.key}
            className={
              ["title", "name", "description", "tagline", "keywords"].includes(
                f.key,
              )
                ? "wide"
                : ""
            }
          >
            {label(f.key)}
            {f.type === "BooleanField" ? (
              <input
                type="checkbox"
                checked={!!fields[f.key]}
                onChange={(e) => update(f.key, e.target.checked)}
              />
            ) : f.key === "description" ? (
              <textarea
                rows={6}
                value={String(fields[f.key] ?? "")}
                onChange={(e) => update(f.key, e.target.value)}
              />
            ) : (
              <input
                type={
                  f.type === "DateField"
                    ? "date"
                    : /Integer|Float/.test(f.type)
                      ? "number"
                      : "text"
                }
                step={f.type === "FloatField" ? "0.1" : undefined}
                required={f.required}
                value={String(fields[f.key] ?? "")}
                onChange={(e) =>
                  update(
                    f.key,
                    e.target.value === "" && f.nullable ? null : e.target.value,
                  )
                }
              />
            )}
          </label>
        ))}
        {Object.entries(info.relations).map(([k, target]) => {
          const selected = Array.isArray(fields[k])
            ? (fields[k] as string[])
            : [];
          return (
            <div className="wide" key={k}>
              <span>{label(k)}</span>
              <div className="lf-tools">
                {selected.map((id) => (
                  <button
                    type="button"
                    key={id}
                    onClick={() =>
                      update(
                        k,
                        selected.filter((x) => x !== id),
                      )
                    }
                  >
                    {names[id] || "—"} <X size={12} />
                  </button>
                ))}
              </div>
              <Lookup
                kind={target}
                onPick={(r) => {
                  if (!selected.includes(r.hash))
                    update(k, [...selected, r.hash]);
                  name({ ...names, [r.hash]: r.title });
                }}
              />
            </div>
          );
        })}
        <div className="wide lf-actions">
          <button
            disabled={save.isPending || (!item && !!info.parent && !parent)}
            className="jf-play"
          >
            <Check size={16} />
            {t("Salvar alterações", "Save changes")}
          </button>
          <button type="button" onClick={() => back()}>
            {t("Voltar ao catálogo", "Back to catalog")}
          </button>
        </div>
        {save.isError && (
          <div role="alert" className="wide">
            {t(
              "Não foi possível salvar. Confira os campos e se alguém editou a ficha antes de você.",
              "Could not save. Check values and reload if someone else edited this entry.",
            )}
          </div>
        )}
        {!!item?.history.length && (
          <details className="wide">
            <summary>
              <FileClock size={16} />{" "}
              {t("Histórico de edições", "Edit history")} ·{" "}
              {item.history.length}
            </summary>
            {item.history.map((h) => (
              <div className="lf-between" key={h.id}>
                {new Date(h.created).toLocaleString()}
                <button
                  className="lf-action"
                  type="button"
                  disabled={save.isPending}
                  onClick={() => {
                    if (
                      confirm(
                        t(
                          "Restaurar a versão anterior a essa edição?",
                          "Restore the version before this edit?",
                        ),
                      )
                    )
                      save.mutate(h.id);
                  }}
                >
                  {t("Restaurar", "Restore")}
                </button>
              </div>
            ))}
          </details>
        )}
      </form>
    </div>
  );
}
function Monitor({ data: d }: { data: Ops }) {
  const t = useCopy(),
    u = d.usage;
  return (
    <section className="st-monitor">
      <div className="st-block">
        <div className="lf-between">
          <h3>{t("Importações", "Imports")}</h3>
          <span>
            {d.auto
              ? t("Varredura ativa", "Scanner on")
              : t("Varredura desligada", "Scanner off")}
          </span>
        </div>
        <p>
          {d.consume
            ? t(
                "Entrada consumida após confirmação.",
                "Remove confirmed inputs.",
              )
            : t("Originais mantidos.", "Originals preserved.")}{" "}
          · MP4 · {t("Resolução de origem", "Source dimensions")}
        </p>
        <div className="lf-muted">
          {d.pending
            ? t("Na fila", "In queue") + " · " + d.pending.count
            : t("Pasta de entrada não montada", "Inbox not mounted")}
        </div>
        {d.pending?.items.map((f, i) => (
          <div key={i} className="st-event">
            {f}
          </div>
        ))}
        {d.imports.map((r) => (
          <div className="st-event" key={r.id}>
            <strong>{r.filename}</strong>{" "}
            {t(states[r.state] || r.state, r.state)}{" "}
            <small>
              {new Date(r.updated).toLocaleString()} · {r.video_size} ·{" "}
              {Math.round(r.byte_count / 1048576)} MB →{" "}
              {r.remote_bytes
                ? Math.round(r.remote_bytes / 1048576) + " MB"
                : "—"}
            </small>
          </div>
        ))}
        {!d.imports.length && (
          <p>
            {t(
              "Os recibos aparecerão a partir das próximas importações.",
              "Receipts will appear after the next imports.",
            )}
          </p>
        )}
      </div>
      <div className="st-block">
        <div className="lf-between">
          <h3>Astra</h3>
          <span>{u.month}</span>
        </div>
        <strong>{u.model}</strong>
        <h3>
          US$ {u.estimated_usd.toFixed(4)} <small>/ {u.limit_usd}</small>
        </h3>
        <progress
          max={u.limit_usd || 1}
          value={u.estimated_usd + u.pending_usd}
        />
        <p>
          {u.requests} {t("chamadas", "requests")} · {u.tokens.toLocaleString()}{" "}
          tokens
        </p>
        <p>{d.transcription.tracks} {t("legendas de IA concluídas no mês","completed AI tracks this month")} · {Math.round((d.transcription.seconds||0)/60)} min</p>
        <small>
          {t(
            "Estimativa local das conversas. Legendas e storage separados.",
            "Chat estimates only. Subtitles and storage billed separately.",
          )}
        </small>
      </div>
      <div className="st-block">
        <h3>{t("Reprodução · 7 dias", "Playback · 7 days")}</h3>
        {d.metrics.map((m) => (
          <div className="st-event" key={m.client + m.media_format}>
            <b>
              {m.client} · {m.media_format.toUpperCase()}
            </b>
            <p>
              {m.count} plays · {m.errors} {t("erros", "errors")} · p95{" "}
              {m.p95 ?? "—"} ms
            </p>
            <small>
              {m.watched ? ((m.stalled / m.watched) * 3600).toFixed(1) : "—"}{" "}
              s/h {t("em espera", "waiting")}
            </small>
          </div>
        ))}
        {!d.metrics.length && (
          <p>
            {t("Sem amostras de reprodução ainda.", "No playback samples yet.")}
          </p>
        )}
      </div>
      <div className="st-block">
        <h3>{t("Origem das escolhas", "Discovery")}</h3>
        <p>
          {t(
            "Reproduções com pelo menos cinco minutos.",
            "Sessions with five minutes watched.",
          )}
        </p>
        {d.discovery.map((r) => (
          <div className="st-event" key={r.surface}>
            {r.surface} · {r.kept} / {r.started}
          </div>
        ))}
      </div>
    </section>
  );
}
export default function StudioDesk() {
  const t = useCopy(),
    [p, setP] = useSearchParams(),
    client = useQueryClient();
  const raw = p.get("kind") || "movie",
    kind: Section = Object.hasOwn(sections, raw) ? (raw as Section) : "movie",
    key = p.get("key") || "",
    monitor = raw === "ops";
  const [input, search] = useState(p.get("q") || ""),
    term = usePause(input),
    [marked, mark] = useState<string[]>([]),
    [batch, setBatch] = useState(""),
    [notice, notify] = useState("");
  const hidden = isHiddenMode(),
    page = Number(p.get("page") || 0);
  const change = (
    params: Record<string, string>,
    reset = true,
    replace = false,
  ) => {
    const q = new URLSearchParams(p);
    if (reset) q.delete("page");
    Object.entries(params).forEach(([k, v]) => (v ? q.set(k, v) : q.delete(k)));
    setP(q, { replace });
    mark([]);
    setBatch("");
  };
  useEffect(() => {
    if (term !== input || term === (p.get("q") || "")) return;
    change({ q: term }, true, true);
  }, [term]);
  useEffect(() => {
    search(p.get("q") || "");
    mark([]);
    setBatch("");
  }, [p]);
  const ops = useQuery({
    queryKey: ["studioOps", hidden],
    queryFn: () => apiClient.get<Ops>("/studio/operations/"),
    refetchInterval: monitor ? 20000 : false,
  });
  const catalog = useQuery({
    queryKey: ["catalogue", kind, p.toString(), hidden],
    queryFn: () => apiClient.get<Page>(api(kind), Object.fromEntries(p)),
    enabled: !monitor && (!key || key === "new"),
  });
  const detail = useQuery({
    queryKey: ["catalogue-edit", kind, key, hidden],
    queryFn: () => apiClient.get<Detail>(api(kind) + key + "/"),
    enabled: !!key && key !== "new" && !monitor,
  });
  const active = key && key !== "new" ? detail : catalog,
    data = catalog.data;
  const count = ops.data?.counts[kind] || 0;
  const group = useMutation({
    mutationFn: (r: Row) =>
      post(api(kind) + "batch/", {
        field: batch,
        target: r.hash,
        hashes: marked,
      }),
    onSuccess: () => {
      notify(t("Seleção atualizada", "Selection updated"));
      mark([]);
      setBatch("");
      void client.invalidateQueries();
    },
  });
  const title = monitor
    ? t("Operação", "Operations")
    : key
      ? key === "new"
        ? t("Nova ficha", "New entry")
        : detail.data?.title || "…"
      : t(sections[kind][0], sections[kind][1]);
  return (
    <main className="jf-page lf-page st-desk">
      <div className="lf-between">
        <span className="jf-kicker">
          JohnFLIX / {t("Estúdio", "Studio")} {hidden ? "· ◆" : ""}
        </span>
        <div className="lf-actions">
          <Link to="/cinema?view=create">
            {t("Criar mostra", "Create programme")} ↗
          </Link>
          <button
            aria-label={t("Atualizar", "Refresh")}
            onClick={() => {
              void client.invalidateQueries();
              notify("");
            }}
          >
            <RefreshCw size={17} />
          </button>
        </div>
      </div>
      <div className="st-grid">
        <nav aria-label={t("Seções do catálogo", "Catalog sections")}>
          {Object.entries(sections).map(([id, [pt, en, I]]) => (
            <Link
              key={id}
              aria-current={!monitor && kind === id ? "page" : undefined}
              to={"/studio?kind=" + id}
            >
              <I size={16} />
              {t(pt, en)}
              <small>{ops.data?.counts[id as Section]?.toLocaleString()}</small>
            </Link>
          ))}
          <Link
            to="/studio?kind=ops"
            aria-current={monitor ? "page" : undefined}
          >
            <Activity size={16} />
            {t("Operação", "Operations")}
          </Link>
        </nav>
        <section className="st-main">
          {key && (
            <button
              className="lf-action"
              onClick={() => change({ key: "" }, false)}
            >
              <ArrowLeft size={14} />
              {t("Catálogo", "Catalogue")}
            </button>
          )}
          <div className="lf-between st-heading">
            <h1>
              {title}
              {!key && !monitor && <sup>{count.toLocaleString()}</sup>}
            </h1>
            {!monitor &&
              !key &&
              (!["movie", "episode"].includes(kind) ? (
                <button
                  className="lf-action"
                  onClick={() => change({ key: "new" }, false)}
                >
                  <Plus size={16} />
                  {t("Criar", "Create")}
                </button>
              ) : (
                <Link className="lf-action" to="/studio?kind=ops">
                  {t("Importações", "Imports")} <ArrowRight size={15} />
                </Link>
              ))}
          </div>
          {!!notice && (
            <button
              role="status"
              onClick={() => notify("")}
              className="lf-notice"
            >
              {notice} ×
            </button>
          )}
          {monitor ? (
            ops.data ? (
              <Monitor data={ops.data} />
            ) : ops.isError ? (
              t("Indisponível", "Unavailable")
            ) : (
              "…"
            )
          ) : active.isError ? (
            <button onClick={() => active.refetch()}>
              {t("Tentar novamente", "Retry")}
            </button>
          ) : active.isPending ? (
            <div className="jf-load" />
          ) : key ? (
            <Form
              kind={kind}
              key={key + (detail.data?.version || "")}
              item={detail.data}
              info={(detail.data || data)!}
              back={(v) => {
                notify(v ? t("Edição salva", "Saved") : "");
                change({ key: v || "" }, false);
              }}
            />
          ) : (
            data && (
              <>
                <div className="lf-between">
                  <label className="lf-search">
                    <Search size={18} />
                    <input
                      type="search"
                      value={input}
                      placeholder={t(
                        "Pesquisar neste catálogo…",
                        "Search this catalog…",
                      )}
                      onChange={(e) => search(e.target.value)}
                    />
                  </label>
                  <select
                    aria-label={t("Ordenação", "Sort")}
                    value={p.get("sort") || "edited"}
                    onChange={(e) => change({ sort: e.target.value })}
                  >
                    <option value="edited">
                      {t("Edição recente", "Last edited")}
                    </option>
                    <option value="recent">
                      {t("Inclusão recente", "Last added")}
                    </option>
                    <option value="name">A — Z</option>
                  </select>
                </div>
                <div className="lf-tools">
                  {Object.entries(data.counts).map(([k, n]) => (
                    <button
                      key={k}
                      aria-pressed={(p.get("issue") || "total") === k}
                      onClick={() => change({ issue: k })}
                    >
                      {t(ptLabels[k], k)} <b>{n.toLocaleString()}</b>
                    </button>
                  ))}
                  {p.get("parent") && (
                    <button onClick={() => change({ parent: "" })}>
                      {t("Remover filtro", "Remove filter")} ×
                    </button>
                  )}
                </div>
                {!!marked.length && (
                  <div className="st-batch">
                    {marked.length} {t("selecionados", "selected")}{" "}
                    <button onClick={() => mark([])}>×</button>
                    <div className="lf-actions">
                      {Object.entries(data.relations).map(([k, target]) => (
                        <button key={k} onClick={() => setBatch(k)}>
                          + {t(sections[target][0], sections[target][1])}
                        </button>
                      ))}
                    </div>
                    {batch && (
                      <Lookup
                        kind={data.relations[batch]}
                        onPick={(r) => {
                          if (
                            confirm(
                              t("Vincular à seleção", "Link to selection") +
                                " · " +
                                r.title +
                                "?",
                            )
                          )
                            group.mutate(r);
                        }}
                      />
                    )}
                    {group.isError &&
                      t("Alteração recusada", "Update rejected")}
                  </div>
                )}
                {data.items.map((r) => (
                  <div className="st-line" key={r.hash}>
                    {Object.keys(data.relations).length > 0 && (
                      <input
                        type="checkbox"
                        aria-label={t("Selecionar ", "Select ") + r.title}
                        checked={marked.includes(r.hash)}
                        onChange={(e) =>
                          mark(
                            e.target.checked
                              ? [...marked, r.hash]
                              : marked.filter((v) => v !== r.hash),
                          )
                        }
                      />
                    )}
                    <Link
                      to={
                        "/studio?" +
                        new URLSearchParams([...p.entries(), ["key", r.hash]])
                      }
                    >
                      <div className="st-thumb">{thumb(r)}</div>
                      <span>
                        <strong>{r.title}</strong>
                        <small>
                          {r.subtitle_text || r.date?.slice(0, 4)}{" "}
                          {r.duration
                            ? Math.ceil(r.duration / 60) + " min"
                            : ""}
                        </small>
                      </span>
                      <small className="st-format">
                        {r.format} {r.height ? Math.round(r.height) + "p" : ""}
                      </small>
                      <ArrowUpRight size={17} />
                    </Link>
                  </div>
                ))}
                {!data.items.length && (
                  <div className="lf-muted">
                    {t("Nenhum resultado.", "No results.")}
                  </div>
                )}
                <div className="lf-actions st-foot">
                  <button
                    disabled={!page}
                    onClick={() => change({ page: String(page - 1) }, false)}
                  >
                    <ChevronLeft />
                  </button>
                  {page + 1}
                  <button
                    disabled={!data.more}
                    onClick={() => change({ page: String(page + 1) }, false)}
                  >
                    <ChevronRight />
                  </button>
                </div>
              </>
            )
          )}
        </section>
      </div>
    </main>
  );
}
