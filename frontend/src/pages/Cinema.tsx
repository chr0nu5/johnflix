import { useState, useEffect, useRef } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams, useNavigate } from "react-router";
import {
  ArrowUpRight,
  Play,
  Ticket,
  RefreshCw,
  Download,
  Upload,
  Tv,
  Radio,
  Search,
  Check,
  Plus,
} from "lucide-react";
import { apiClient } from "../lib/api";
import { isHiddenMode } from "../lib/hidden";
import { poster } from "../lib/poster";
import { useCopy } from "../components/Lume";
import { formatTime } from "../components/player/format";

type Work = {
  hash: string;
  title: string;
  cover: string;
  backdrop: string;
  duration: number;
  resume: number;
  year?: number;
  type: string;
  saved?: boolean;
};
type Recipe = {
  version: number;
  title: string;
  author: string;
  note: string;
  opening: string;
  mood: string;
  minutes: number;
  required: string;
  exclude: string[];
  unseen: boolean;
};
type Show = {
  recipe: Recipe;
  items: Work[];
  total: number;
  options: number;
  openings: number;
};
type Entry = {
  key: string;
  category: string;
  updated: string;
  items: Work[];
  data: { text?: string; avoid?: string[]; recipe?: Recipe };
};
type Stat = { started: number; completed: number; seconds: number | null };
type Diary = {
  entries: Entry[];
  year: number;
  stats: { movie: Stat; episode: Stat };
};
type Room = {
  items: Work[];
  voted: boolean;
  code: string;
  matched: boolean;
  joined: boolean;
  purpose: string;
};
const post = <T,>(path: string, data: object) =>
  apiClient.post<T>("/cinema/" + path + "/", {
    ...data,
    hidden: isHiddenMode(),
  });
const moods: Record<string, [string, string]> = {
  love: ["Romance", "Romance"],
  road: ["Aventura", "Adventure"],
  edge: ["Suspense", "Thriller"],
  world: ["Fantasia e ficção", "Sci-fi and fantasy"],
  laugh: ["Comédia", "Comedy"],
  docs: ["Documentário", "Documentary"],
  drama: ["Drama", "Drama"],
  action: ["Ação", "Action"],
  fear: ["Terror", "Horror"],
  family: ["Família", "Family"],
};
const base: Recipe = {
  version: 1,
  title: "",
  author: "",
  note: "",
  mood: "",
  minutes: 120,
  required: "",
  opening: "short",
  unseen: false,
  exclude: [],
};
const toggle = (a: string[], k: string) =>
  a.includes(k) ? a.filter((x) => x !== k) : [...a, k];
function Art() {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const context = ref.current?.getContext("2d");
    if (context) poster(context);
  }, []);
  return <canvas aria-hidden="true" width="2048" height="840" ref={ref} />;
}
function exportRecipe(r: Recipe) {
  const a = document.createElement("a"),
    url = URL.createObjectURL(
      new Blob([JSON.stringify(r, null, 2)], { type: "application/json" }),
    );
  a.download = "johnflix-matinee.json";
  a.href = url;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function Mood({ current, set }: { current: string; set: (s: string) => void }) {
  const t = useCopy();
  return (
    <select
      aria-label={t("Estilo", "Genre")}
      value={current}
      onChange={(e) => set(e.target.value)}
    >
      <option value="">{t("Todos os estilos", "All genres")}</option>
      {Object.entries(moods).map(([k, v]) => (
        <option key={k} value={k}>
          {t(...v)}
        </option>
      ))}
    </select>
  );
}
function Avoid({
  value,
  set,
}: {
  value: string[];
  set: (s: string[]) => void;
}) {
  const t = useCopy();
  return (
    <div className="lf-tools">
      {Object.entries(moods).map(([k, v]) => (
        <button
          key={k}
          type="button"
          aria-pressed={value.includes(k)}
          onClick={() => set(toggle(value, k))}
        >
          {value.includes(k) ? "− " : ""}
          {t(...v)}
        </button>
      ))}
    </div>
  );
}
function WorkRow({ w, children }: { w: Work; children?: React.ReactNode }) {
  const t = useCopy();
  return (
    <div className="lf-work">
      <Link to={"/player/" + w.hash} className="lf-worklink">
        {w.cover ? <img src={w.cover} alt="" loading="lazy" /> : <Ticket />}
        <div>
          <small>
            {w.year} ·{" "}
            {w.type === "movie"
              ? t("Filme", "Movie")
              : t("Episódio", "Episode")}{" "}
            · {Math.ceil(w.duration / 60)} min
          </small>
          <h3>{w.title}</h3>
          {!!w.resume && (
            <small>
              {t("Retomar em", "Resume at")} {formatTime(w.resume)}
            </small>
          )}
          {w.saved && <small> · {t("Na sua lista", "On your list")}</small>}
        </div>
      </Link>
      {children}
    </div>
  );
}
function Duet({ play }: { play: (ws: Work[]) => void }) {
  const t = useCopy(),
    [code, write] = useState(""),
    [room, set] = useState<Room>(),
    [chosen, pick] = useState<string[]>([]);
  const action = useMutation({
    mutationFn: (action: string) =>
      post<Room>("room", {
        action,
        code: room?.code || code.trim(),
        hashes: chosen,
      }),
    onSuccess: (r) => {
      set(r || undefined);
      pick([]);
    },
  });
  const status = useQuery({
    queryKey: ["room", room?.code],
    queryFn: () => post<Room>("room", { action: "poll", code: room?.code }),
    enabled: !!room && !room.matched,
    refetchInterval: (q) =>
      q.state.error || q.state.data?.matched ? false : 4000,
    retry: false,
  });
  const r = status.data?.matched ? status.data : room;
  return (
    <div className="lf-split">
      <div>
        <h1>{t("A dois.", "For two.")}</h1>
        <p>
          {t(
            "Compartilhe o código com outra conta. Cada pessoa escolhe em segredo. Só as escolhas em comum aparecem no final.",
            "Share a code with another account. Vote privately and see only your matches.",
          )}
        </p>
      </div>
      <section>
        {!room ? (
          <>
            <button
              className="jf-play"
              onClick={() => action.mutate("duo")}
              disabled={action.isPending}
            >
              {t("Abrir sala", "New room")}
            </button>
            <div className="lf-actions">
              <input
                placeholder={t("Código da outra pessoa", "Room code")}
                value={code}
                onChange={(e) => write(e.target.value)}
              />
              <button
                className="lf-action"
                disabled={!code || action.isPending}
                onClick={() => action.mutate("join")}
              >
                {t("Entrar", "Join")}
              </button>
            </div>
          </>
        ) : (
          <>
            <div className="lf-between">
              <strong>{room.code} · 10 min</strong>
              <button onClick={() => action.mutate("close")}>
                {t("Encerrar", "Close")}
              </button>
            </div>
            <p>
              {r?.matched
                ? t("Deu match", "Your matches")
                : room.voted
                  ? t(
                      "Voto guardado. Aguardando o outro voto.",
                      "Waiting for another vote.",
                    )
                  : t(
                      "Marque os filmes que toparia ver.",
                      "Choose films you would watch.",
                    )}
            </p>
            {r?.items.map((w) => (
              <WorkRow key={w.hash} w={w}>
                {r.matched ? (
                  <button
                    className="jf-play"
                    aria-label={t("Assistir", "Play")}
                    onClick={() => play([w])}
                  >
                    <Play />
                  </button>
                ) : (
                  <button
                    className="lf-action"
                    disabled={room.voted}
                    aria-pressed={chosen.includes(w.hash)}
                    onClick={() => pick(toggle(chosen, w.hash))}
                  >
                    {chosen.includes(w.hash) ? <Check /> : <Plus />}
                  </button>
                )}
              </WorkRow>
            ))}
            {r?.matched &&
              !r.items.length &&
              t("Sem coincidências desta vez.", "No matches this time.")}
            {!room.voted && !r?.matched && (
              <button
                disabled={!chosen.length || action.isPending}
                onClick={() => action.mutate("vote")}
                className="jf-play"
              >
                {t("Confirmar escolhas", "Confirm picks")}
              </button>
            )}
          </>
        )}
        {(status.isError || action.isError) && (
          <p role="alert">
            {t(
              "Confira o código. Salas expiram após 10 minutos.",
              "Check the code. Rooms expire in ten minutes.",
            )}{" "}
            <button
              onClick={() => {
                set(undefined);
                action.reset();
              }}
            >
              {t("Recomeçar", "Reset")}
            </button>
          </p>
        )}
      </section>
    </div>
  );
}
function Station({ play }: { play: (w: Work[], at: number) => void }) {
  const t = useCopy(),
    [mood, set] = useState("");
  const { data, isError, dataUpdatedAt } = useQuery({
    queryKey: ["station", mood, isHiddenMode()],
    queryFn: () =>
      apiClient.get<{ items: Work[]; position: number }>("/cinema/channel/", {
        mood,
      }),
    staleTime: 0,
    refetchInterval: 30000,
  });
  const now = data?.items[0];
  return (
    <>
      <div className="lf-between">
        <h1>{t("No ar.", "On air.")}</h1>
        <Mood current={mood} set={set} />
      </div>
      {data && now ? (
        <div className="lf-split">
          <div className="lf-air">
            <img alt="" src={now.backdrop} />
            <small className="jf-kicker">
              <Radio size={15} /> {t("Em exibição", "Now playing")} ·{" "}
              {formatTime(data.position)}
            </small>
            <h2>{now.title}</h2>
            <button
              className="jf-play"
              onClick={() =>
                play(
                  data.items,
                  Math.min(
                    data.position + (Date.now() - dataUpdatedAt) / 1000,
                    now.duration - 1,
                  ),
                )
              }
            >
              <Play />
              {t("Entrar no canal", "Tune in")}
            </button>
            <button className="lf-action" onClick={() => play([now], 0)}>
              {t("Do início", "Start over")}
            </button>
          </div>
          <div>
            <span className="jf-kicker">{t("Em seguida", "Coming up")}</span>
            {data.items.slice(1).map((w) => (
              <WorkRow key={w.hash} w={w} />
            ))}
          </div>
        </div>
      ) : data || isError ? (
        t("Sem programação disponível.", "No programme available.")
      ) : (
        "…"
      )}
    </>
  );
}
function Scenes() {
  const t = useCopy(),
    [q, write] = useState(""),
    [query, set] = useState("");
  const { data, isFetching, isError } = useQuery({
    queryKey: ["scene", query, isHiddenMode()],
    queryFn: () =>
      apiClient.get<{
        items: (Work & { text: string; start: number; language: string })[];
      }>("/cinema/scenes/", { q: query }),
    enabled: query.length >= 3,
  });
  return (
    <div className="lf-split">
      <div>
        <h1>{t("Uma fala.", "A line.")}</h1>
        <p>
          {t(
            "Lembra da frase? Procure trechos nas legendas já indexadas.",
            "Find words in indexed subtitles.",
          )}
        </p>
      </div>
      <div>
        <form
          className="lf-actions"
          onSubmit={(e) => {
            e.preventDefault();
            set(q.trim());
          }}
        >
          <input
            placeholder={t("Três letras ou mais", "Three characters or more")}
            value={q}
            onChange={(e) => write(e.target.value)}
          />
          <button className="jf-play" disabled={q.trim().length < 3}>
            <Search size={17} /> {t("Buscar", "Search")}
          </button>
        </form>
        {isFetching
          ? "…"
          : isError
            ? t("Busca indisponível", "Unavailable")
            : data && !data.items.length
              ? t(
                  "Nenhuma fala indexada encontrada.",
                  "No indexed dialogue found.",
                )
              : data?.items.map((s, i) => (
                  <Link
                    className="lf-quote"
                    key={i}
                    to={"/player/" + s.hash + "?at=" + Math.max(s.start - 2, 0)}
                    state={{
                      continuing: true,
                      kind: s.type,
                      surface: "search",
                    }}
                  >
                    <h3>“{s.text}”</h3>
                    <small>
                      {s.title} · {formatTime(s.start)} · {s.language} ↗
                    </small>
                  </Link>
                ))}
      </div>
    </div>
  );
}

export default function Cinema() {
  const t = useCopy(),
    [params, setParams] = useSearchParams(),
    client = useQueryClient(),
    go = useNavigate(),
    hidden = isHiddenMode();
  const view = params.get("view") || "show",
    planning = ["show", "create"].includes(view);
  const presets = [
    {
      ...base,
      title: t("Depois da chuva.", "After the rain."),
      note: t(
        "Encontros, desencontros e as luzes da cidade.",
        "Close encounters and city lights.",
      ),
      mood: "love",
    },
    {
      ...base,
      title: t("Último desvio.", "One last turn."),
      note: t(
        "O primeiro episódio abre uma noite de suspense.",
        "Start a night of suspense with a pilot.",
      ),
      opening: "episode",
      mood: "edge",
      minutes: 150,
    },
    {
      ...base,
      title: t("Além da Terra.", "Beyond Earth."),
      note: t("Outros mundos em dois atos.", "Other worlds in two acts."),
      mood: "world",
      minutes: 180,
    },
  ];
  const [recipe, build] = useState(presets[0]),
    [offset, swap] = useState(0),
    [intro, reel] = useState(0),
    [notice, tell] = useState(""),
    [year, setYear] = useState(new Date().getFullYear()),
    [code, write] = useState(""),
    [deadline, until] = useState("");
  const [spec, set] = useState(recipe);
  useEffect(() => {
    const id = setTimeout(() => set(recipe), 220);
    return () => clearTimeout(id);
  }, [recipe]);
  const change = (delta: Partial<Recipe>) => {
    build({ ...recipe, ...delta });
    swap(0);
    reel(0);
    tell("");
    if (delta.minutes !== undefined) until("");
  };
  const open = (r: Recipe) => {
    change(r);
    setParams({ view: "show" });
  };
  const { data: diary } = useQuery({
    queryKey: ["diary", hidden, year],
    queryFn: () => apiClient.get<Diary>("/cinema/diary/", { year }),
  });
  const session = useQuery({
    queryKey: ["programme", hidden, spec, offset, intro],
    queryFn: () => post<Show>("programme", { recipe: spec, offset, intro }),
    enabled: planning && !!spec.title.trim(),
    retry: false,
  });
  const d = spec === recipe ? session.data : undefined;
  const save = useMutation({
    mutationFn: (body: object) => post("diary", body),
    onSuccess: () => {
      void client.invalidateQueries();
      tell(t("Diário atualizado.", "Diary updated."));
    },
    onError: () => tell(t("Confira a seleção.", "Check the selection.")),
  });
  const send = useMutation({
    mutationFn: () =>
      post("room", {
        action: "send",
        code,
        hashes: d?.items.map((w) => w.hash),
      }),
    onSuccess: () => {
      write("");
      tell(t("Confirme na sua TV.", "Confirm on your TV."));
    },
    onError: () =>
      tell(
        t(
          "Confira a conta e o código na TV.",
          "Check the account and TV code.",
        ),
      ),
  });
  function play(ws: Work[], at?: number) {
    if (!ws.length) return;
    go("/player/" + ws[0].hash + "?at=" + (at ?? ws[0].resume ?? 0), {
      state: {
        continuing: true,
        kind: ws[0].type,
        surface: view === "channel" ? "channel" : "matinee",
        queue: ws
          .slice(1)
          .map((w) => ({
            hash: w.hash,
            kind: w.type,
            at: at === undefined ? w.resume : 0,
          })),
      },
    });
  }
  async function load(file: File) {
    try {
      if (file.size > 8192) throw Error();
      const data = JSON.parse(await file.text());
      const result = await post<Show>("programme", { recipe: data });
      open(result.recipe);
    } catch {
      tell(
        t(
          "Arquivo inválido. Use uma receita JSON v1 de até 8 KB.",
          "Use a valid v1 JSON recipe up to 8 KB.",
        ),
      );
    }
  }
  const avoid =
    diary?.entries.find((e) => e.category === "taste")?.data.avoid || [];
  const menus = [
    ["show", t("Em cartaz", "Now showing")],
    ["create", t("Criar mostra", "Create")],
    ["channel", t("Canais", "Channels")],
    ...(!hidden ? [["duo", t("A dois", "For two")]] : []),
    ["scenes", t("Por fala", "By dialogue")],
    ["diary", t("Diário", "Diary")],
  ];
  return (
    <main className="jf-page lf-page lf-theatre">
      <div className="lf-between lf-top">
        <Link to="/cinema" className="jf-kicker">
          <Ticket size={17} /> {t("Matinê", "Matinee")}
        </Link>
        <nav className="lf-tools">
          {menus.map(([k, v]) => (
            <button
              key={k}
              aria-pressed={k === view}
              onClick={() => {
                tell("");
                setParams({ view: k });
              }}
            >
              {v}
            </button>
          ))}
        </nav>
      </div>
      {notice && (
        <button role="status" className="lf-notice" onClick={() => tell("")}>
          {notice} ×
        </button>
      )}
      {view === "channel" ? (
        <Station play={play} />
      ) : view === "duo" && !hidden ? (
        <Duet play={play} />
      ) : view === "scenes" ? (
        <Scenes />
      ) : view === "diary" ? (
        <>
          <div className="lf-between">
            <h1>{t("Meu diário.", "My diary.")}</h1>
            <input
              aria-label={t("Ano", "Year")}
              type="number"
              min={1900}
              max={2200}
              value={year}
              onChange={(e) => setYear(Number(e.target.value))}
            />
          </div>
          {diary && (
            <>
              <div className="lf-split">
                <section className="st-block">
                  <span className="jf-kicker">
                    {year} ·{" "}
                    {t(
                      "Progresso atualizado no ano",
                      "Progress updated this year",
                    )}
                  </span>
                  {Object.entries(diary.stats).map(([k, v]) => (
                    <div key={k}>
                      <h2>
                        {v.completed} / {v.started}
                      </h2>
                      <p>
                        {k === "movie"
                          ? t("Filmes", "Movies")
                          : t("Episódios", "Episodes")}{" "}
                        · {t("concluídos de iniciados", "completed of started")}
                      </p>
                    </div>
                  ))}
                </section>
                <div>
                  <h3>{t("Prefiro evitar", "I prefer to skip")}</h3>
                  <p>
                    {t(
                      "Estilos a excluir das sugestões do Pulso e das sessões.",
                      "Genres to exclude from Pulse and screenings.",
                    )}
                  </p>
                  <Avoid
                    value={avoid}
                    set={(v) => {
                      if (!save.isPending)
                        save.mutate({ category: "taste", avoid: v });
                    }}
                  />
                  <Link to="/pulso" className="lf-action">
                    {t("Abrir Pulso", "Open Pulse")} ↗
                  </Link>
                </div>
              </div>
              <div className="lf-tickets">
                {diary.entries
                  .filter((e) => e.category !== "taste")
                  .map((e) => (
                    <article className="st-block" key={e.key}>
                      <div className="lf-between">
                        <small>
                          {new Date(e.updated).toLocaleDateString()}
                        </small>
                        <button
                          onClick={() => {
                            if (
                              confirm(
                                t("Remover do diário?", "Remove from diary?"),
                              )
                            )
                              save.mutate({
                                category: e.category,
                                key: e.key,
                                remove: true,
                              });
                          }}
                        >
                          {t("Excluir", "Remove")}
                        </button>
                      </div>
                      {e.data.recipe && <h2>{e.data.recipe.title}</h2>}
                      <p>{e.data.text}</p>
                      {e.items.map((w) => (
                        <WorkRow key={w.hash} w={w} />
                      ))}
                      <div className="lf-actions">
                        {e.items.length > 0 && (
                          <button
                            className="lf-action"
                            onClick={() => play(e.items)}
                          >
                            <Play size={16} />
                            {t("Assistir", "Play")}
                          </button>
                        )}
                        {e.data.recipe && (
                          <button
                            className="lf-action"
                            onClick={() => open(e.data.recipe!)}
                          >
                            {t("Remontar", "Rebuild")} ↗
                          </button>
                        )}
                      </div>
                    </article>
                  ))}
              </div>
              {!diary.entries.some((e) => e.category !== "taste") && (
                <button className="lf-action" onClick={() => open(recipe)}>
                  {t("Guardar o primeiro ingresso", "Save your first ticket")}{" "}
                  ↗
                </button>
              )}
            </>
          )}
        </>
      ) : (
        <>
          <section
            className="lf-bill"
            data-print={Math.max(
              0,
              presets.findIndex((p) => p.title === recipe.title),
            )}
          >
            <Art />
            {presets.slice(1).some((p) => p.title === recipe.title) &&
              d?.items.at(-1)?.backdrop && (
                <img
                  className="lf-real"
                  alt=""
                  src={d.items.at(-1)?.backdrop}
                />
              )}
            <div className="lf-copy" key={recipe.title}>
              <small className="jf-kicker">
                {recipe.author || t("Mostras JohnFLIX", "JohnFLIX presents")} ·{" "}
                {recipe.minutes} min
              </small>
              <h1>{recipe.title || "…"}</h1>
              <p>{recipe.note}</p>
            </div>
            {view === "show" && (
              <div className="lf-series">
                {presets.map((p, i) => (
                  <button
                    key={i}
                    aria-label={p.title}
                    aria-pressed={p.title === recipe.title}
                    onClick={() => change(p)}
                  >
                    0{i + 1}
                  </button>
                ))}
              </div>
            )}
          </section>
          <div className="lf-split lf-programme">
            <aside>
              <div className="lf-between">
                <span className="jf-kicker">
                  {t("Sua sessão", "Your screening")}
                </span>
                <button
                  className="lf-action"
                  onClick={() =>
                    setParams({ view: view === "create" ? "show" : "create" })
                  }
                >
                  {view === "create"
                    ? t("Concluir", "Done")
                    : t("Personalizar", "Customise")}{" "}
                  <ArrowUpRight size={14} />
                </button>
              </div>
              {view === "create" && (
                <div className="lf-fields">
                  {(["title", "note", "author", "required"] as const).map(
                    (field, i) => (
                      <label key={field}>
                        {
                          [
                            t("Título", "Title"),
                            t("Nota da curadoria", "Programme note"),
                            t("Curadoria", "Author"),
                            t(
                              "Filme obrigatório (título exato)",
                              "Required movie (exact title)",
                            ),
                          ][i]
                        }
                        <input
                          maxLength={[64, 150, 48, 120][i]}
                          value={recipe[field]}
                          onChange={(e) => change({ [field]: e.target.value })}
                        />
                      </label>
                    ),
                  )}
                  <label>
                    {t("Evitar na mostra", "Avoid in programme")}
                    <Avoid
                      value={recipe.exclude}
                      set={(exclude) => change({ exclude })}
                    />
                  </label>
                </div>
              )}
              <div className="lf-fields">
                <div className="lf-pair">
                  <label>
                    {t("Tempo em minutos", "Minutes")}
                    <input
                      type="number"
                      min={5}
                      max={360}
                      value={recipe.minutes || ""}
                      onChange={(e) =>
                        change({ minutes: Number(e.target.value) })
                      }
                    />
                  </label>
                  <label>
                    {t("Ou terminar até", "Or finish by")}
                    <input
                      type="time"
                      value={deadline}
                      onChange={(e) => {
                        const v = e.target.value;
                        if (!v) {
                          until("");
                          return;
                        }
                        const [h, m] = v.split(":").map(Number),
                          date = new Date(),
                          mins =
                            (1440 +
                              h * 60 +
                              m -
                              date.getHours() * 60 -
                              date.getMinutes() -
                              (date.getSeconds() ? 1 : 0)) %
                            1440;
                        change({ minutes: Math.min(360, mins) });
                        until(v);
                      }}
                    />
                  </label>
                </div>
                <div className="lf-pair">
                  <label>
                    {t("Abertura", "Opening")}
                    <select
                      value={recipe.opening}
                      onChange={(e) => change({ opening: e.target.value })}
                    >
                      <option value="short">{t("Curta", "Short")}</option>
                      <option value="episode">{t("Piloto", "Pilot")}</option>
                      <option value="none">{t("Sem abertura", "None")}</option>
                    </select>
                  </label>
                  <label>
                    {t("Principal", "Feature")}
                    <Mood
                      current={recipe.mood}
                      set={(mood) => change({ mood })}
                    />
                  </label>
                </div>
                <label>
                  <input
                    type="checkbox"
                    checked={recipe.unseen}
                    onChange={(e) => change({ unseen: e.target.checked })}
                  />{" "}
                  {t("Somente inéditos para mim", "Only unseen titles")}
                </label>
              </div>
              {!hidden && (
                <div className="lf-actions">
                  <button
                    className="lf-action"
                    disabled={!d}
                    onClick={() => d && exportRecipe(d.recipe)}
                  >
                    <Download size={15} />
                    {t("Receita", "Recipe")}
                  </button>
                  <label className="lf-action">
                    <Upload size={15} />
                    {t("Importar", "Import")}
                    <input
                      className="sr-only"
                      type="file"
                      accept=".json"
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        if (f) void load(f);
                        e.target.value = "";
                      }}
                    />
                  </label>
                  <button
                    className="lf-action"
                    disabled={!d || save.isPending}
                    onClick={() => save.mutate({ category: "recipe", recipe })}
                  >
                    {t("Salvar mostra", "Save programme")}
                  </button>
                </div>
              )}
            </aside>
            <section className="lf-paper" aria-live="polite">
              <div className="lf-between">
                <strong>JohnFLIX</strong>
                <small>
                  {t("Ingresso", "Ticket")} / {recipe.minutes} MIN
                </small>
              </div>
              {session.isError ||
              !recipe.title.trim() ||
              recipe.minutes < 5 ||
              recipe.minutes > 360 ? (
                <p>
                  {t(
                    "Informe um título, de 5 a 360 minutos e estilos compatíveis.",
                    "Use a title, 5 to 360 minutes and compatible genres.",
                  )}
                </p>
              ) : !d ? (
                <div className="jf-load" />
              ) : d.items.length ? (
                <>
                  {d.items.map((w, i) => {
                    const first = i < d.items.length - 1;
                    return (
                      <WorkRow w={w} key={w.hash}>
                        {(first ? d.openings : d.options) > 1 && (
                          <button
                            className="lf-action"
                            onClick={() =>
                              first ? reel(intro + 1) : swap(offset + 1)
                            }
                          >
                            <RefreshCw size={14} />
                            {t("Trocar", "Swap")}
                          </button>
                        )}
                      </WorkRow>
                    );
                  })}
                  {d.items.length === 1 && recipe.opening !== "none" && (
                    <small>
                      {t(
                        "Sem abertura compatível. Sessão em um ato.",
                        "No matching opening. One act only.",
                      )}
                    </small>
                  )}
                  <div className="lf-tear" />
                  <div className="lf-between">
                    <b>{Math.ceil(d.total / 60)} min</b>
                    <span>
                      {recipe.minutes - Math.ceil(d.total / 60)} min{" "}
                      {t("livres", "to spare")}
                    </span>
                  </div>
                  <div className="lf-actions">
                    <button className="jf-play" onClick={() => play(d.items)}>
                      <Play size={16} fill="currentColor" />
                      {t("Iniciar sessão", "Start screening")}
                    </button>
                    <button
                      className="lf-action"
                      disabled={save.isPending}
                      onClick={() =>
                        save.mutate({
                          category: "ticket",
                          recipe,
                          hashes: d.items.map((w) => w.hash),
                        })
                      }
                    >
                      <Ticket size={17} />
                      {t("Guardar", "Keep")}
                    </button>
                  </div>
                  {!hidden && (
                    <details>
                      <summary>
                        <Tv size={15} /> Apple TV / Android TV / Samsung / LG
                      </summary>
                      <div className="lf-actions">
                        <input
                          value={code}
                          placeholder={t("Código exibido na TV", "TV code")}
                          onChange={(e) => write(e.target.value)}
                        />
                        <button
                          className="lf-action"
                          disabled={!code || send.isPending}
                          onClick={() => send.mutate()}
                        >
                          {t("Enviar", "Send")}
                        </button>
                      </div>
                    </details>
                  )}
                </>
              ) : (
                <>
                  <h3>
                    {t(
                      "Nenhuma obra cabe nesta sessão.",
                      "Nothing fits this screening.",
                    )}
                  </h3>
                  <p>
                    {recipe.required
                      ? t(
                          "Confira o título obrigatório ou aumente a duração.",
                          "Check the required title or increase the time.",
                        )
                      : t(
                          "Experimente mais tempo ou outro gênero. Seu diário também pode excluir estilos.",
                          "Try another genre or more time. Diary preferences also apply.",
                        )}
                  </p>
                </>
              )}
            </section>
          </div>
        </>
      )}
    </main>
  );
}
