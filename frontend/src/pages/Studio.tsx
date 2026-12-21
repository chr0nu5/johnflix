import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, History, Search } from "lucide-react";
import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { useCopy } from "../components/Lume";
import { ErrorState } from "../components/PageStates";
import { apiClient } from "../lib/api";
import { isHiddenMode } from "../lib/hidden";
import type { GenreTag, HomeMovie } from "../lib/types";
import { normalizeList, yearOf } from "../lib/utils";

type Catalog = {
  counts: Record<string, number>;
  items: HomeMovie[];
  more: boolean;
};
type Fields = Record<string, string | number | null | boolean | string[]>;
type Editor = {
  names: Record<string, string>;
  fields: Fields;
  tmdb: boolean;
  version: string;
  history: { id: number; created_at: string; before: Fields; after: Fields }[];
};
type Option = { id: number; fields: Fields };

function Taxonomy({
  kind,
  selected,
  names,
  onChange,
}: {
  kind: "genre" | "tag";
  selected: string[];
  names: Record<string, string>;
  onChange: (hashes: string[]) => void;
}) {
  const copy = useCopy();
  const [q, setQ] = useState("");
  const [added, setAdded] = useState<Record<string, string>>({});
  const { data } = useQuery({
    queryKey: ["studio-facet", kind, q],
    queryFn: () =>
      apiClient.get<unknown>(`/${kind}s/`, { search: q, page_size: 50 }),
    enabled: kind === "genre" || q.trim().length >= 2,
  });
  const choices = normalizeList<GenreTag>(data).filter(
    (g) => !selected.includes(g.hash),
  );
  return (
    <fieldset>
      <legend>
        {kind === "genre"
          ? copy("Gêneros", "Genres")
          : copy("Elenco e tags", "Cast and tags")}
      </legend>
      {kind === "tag" && (
        <input
          type="search"
          placeholder={copy("Procurar nome", "Search names")}
          value={q}
          onKeyDown={(e) => {
            if (e.key === "Enter") e.preventDefault();
          }}
          onChange={(e) => setQ(e.target.value)}
        />
      )}
      <div className="jf-controls">
        {selected.map((h) => (
          <button
            type="button"
            aria-pressed="true"
            key={h}
            onClick={() => onChange(selected.filter((k) => k !== h))}
          >
            {names[h] || added[h] || h} ×
          </button>
        ))}
        {choices.slice(0, kind === "genre" ? 50 : 6).map((g) => (
          <button
            type="button"
            key={g.hash}
            onClick={() => {
              setAdded({ ...added, [g.hash]: g.name });
              onChange([...selected, g.hash]);
              setQ("");
            }}
          >
            + {g.name}
          </button>
        ))}
      </div>
    </fieldset>
  );
}

function Edit({ hash, info }: { hash: string; info: Editor }) {
  const copy = useCopy();
  const cache = useQueryClient();
  const [draft, setDraft] = useState(info.fields);
  const [query, setQuery] = useState(String(info.fields.title));
  const [candidate, select] = useState<Option>();
  const hidden = isHiddenMode();
  const url = `/studio/movies/${hash}/`;
  const preview = useMutation({
    mutationFn: () => apiClient.post<Option[]>(url + "preview/", { query }),
  });
  const save = useMutation({
    mutationFn: (restore?: number) =>
      apiClient.post<Editor>(url, {
        hidden,
        version: info.version,
        fields: draft,
        restore,
      }),
    onSuccess: (data) => {
      cache.setQueryData(["editor", hash], data);
      void cache.invalidateQueries({
        predicate: (q) => q.queryKey[0] !== "editor",
      });
    },
  });
  const labels: Record<string, string> = {
    title: copy("Título", "Title"),
    tagline: copy("Frase de destaque", "Tagline"),
    description: copy("Sinopse", "Synopsis"),
    date: copy("Estreia", "Release date"),
    original_language: copy("Idioma original", "Original language"),
    tmdb_rating: copy("Nota TMDB", "TMDB rating"),
    tmdb_votes: copy("Votos", "Votes"),
    keywords: copy("Palavras-chave", "Keywords"),
    bypass_metadata: copy(
      "Proteger de enriquecimento automático",
      "Skip automatic enrichment",
    ),
  };
  const dirty = Object.keys(draft).some((k) => draft[k] !== info.fields[k]);
  return (
    <div className="jf-editor">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate(undefined);
        }}
      >
        <div className="jf-row">
          <h2>{copy("Editar ficha", "Edit details")}</h2>
          <Link to={`/filme/${hash}`}>
            {copy("Ver filme", "View film")} <ArrowRight size={16} />
          </Link>
        </div>
        {Object.keys(labels).map((key) => {
          const numeric = key.startsWith("tmdb");
          const props = {
            value: String(draft[key] ?? ""),
            onChange: (
              e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>,
            ) => {
              const value = e.target.value;
              setDraft({
                ...draft,
                [key]: value ? (numeric ? Number(value) : value) : null,
              });
            },
          };
          return (
            <label key={key}>
              {labels[key]}
              {key === "description" ? (
                <textarea rows={6} {...props} />
              ) : key === "bypass_metadata" ? (
                <input
                  type="checkbox"
                  checked={!!draft[key]}
                  onChange={(e) =>
                    setDraft({ ...draft, [key]: e.target.checked })
                  }
                />
              ) : (
                <input
                  type={numeric ? "number" : key === "date" ? "date" : "text"}
                  min={numeric ? 0 : undefined}
                  max={key === "tmdb_rating" ? 10 : undefined}
                  step={key === "tmdb_rating" ? "any" : undefined}
                  required={key === "title"}
                  {...props}
                />
              )}
            </label>
          );
        })}
        {(["genre", "tag"] as const).map((kind) => (
          <Taxonomy
            key={kind}
            kind={kind}
            names={info.names}
            selected={draft[kind] as string[]}
            onChange={(values) => setDraft({ ...draft, [kind]: values })}
          />
        ))}
        <button className="jf-play" disabled={!dirty || save.isPending}>
          {copy("Salvar versão", "Save revision")}
        </button>
        {dirty && (
          <button
            className="jf-link ml-5"
            type="button"
            onClick={() => setDraft(info.fields)}
          >
            {copy("Descartar", "Discard")}
          </button>
        )}
        {!dirty && info.history.length > 0 && (
          <p role="status">
            {copy("Última edição", "Last edit")} ·{" "}
            {new Date(info.history[0].created_at).toLocaleString()}
          </p>
        )}
        {save.isError && (
          <p role="alert">
            {copy(
              "Falha ao salvar. Confira os campos ou recarregue a versão atual.",
              "Check the fields or reload to see the latest revision.",
            )}
          </p>
        )}
      </form>
      <aside>
        {info.tmdb && !hidden && (
          <>
            <h2>{copy("Enriquecer com TMDB", "Enrich with TMDB")}</h2>
            <form
              className="jf-prompt"
              onSubmit={(e) => {
                e.preventDefault();
                select(undefined);
                preview.mutate();
              }}
            >
              <input
                aria-label="TMDB"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
              <button
                aria-label={copy("Consultar", "Look up")}
                disabled={preview.isPending}
              >
                <Search size={18} />
              </button>
            </form>
            {preview.isError && (
              <p role="alert">
                {copy("TMDB indisponível.", "TMDB unavailable.")}
              </p>
            )}
            {preview.data?.length === 0 && (
              <p>{copy("Nenhum resultado.", "No matches.")}</p>
            )}
            {preview.data?.map((option) => (
              <button
                className="jf-choice"
                key={option.id}
                aria-pressed={option.id === candidate?.id}
                onClick={() => select(option)}
              >
                {option.fields.title} ·{" "}
                {yearOf(String(option.fields.date || ""))}
              </button>
            ))}
            {candidate && (
              <div className="jf-preview">
                {Object.entries(candidate.fields).map(([key, v]) => (
                  <button
                    key={key}
                    className="jf-choice"
                    disabled={draft[key] === v}
                    onClick={() => setDraft({ ...draft, [key]: v })}
                  >
                    <b>
                      {draft[key] === v ? "✓ " : "+ "}
                      {labels[key]}
                    </b>{" "}
                    {v}
                  </button>
                ))}
                <button
                  className="jf-link"
                  onClick={() => setDraft({ ...draft, ...candidate.fields })}
                >
                  {copy("Usar todos no rascunho", "Apply all to draft")}{" "}
                  <ArrowLeft size={16} />
                </button>
              </div>
            )}
            <small>
              This product uses the TMDB API but is not endorsed or certified by
              TMDB.
            </small>
          </>
        )}
        <h2 className="mt-8">
          <History size={20} className="inline" /> {copy("Versões", "History")}
        </h2>
        {!info.history.length && (
          <p>{copy("Nenhuma edição até agora.", "No edits yet.")}</p>
        )}
        {info.history.map((h) => (
          <details key={h.id}>
            <summary>{new Date(h.created_at).toLocaleString()}</summary>
            {Object.keys(h.before)
              .filter(
                (k) =>
                  JSON.stringify(h.before[k]) !== JSON.stringify(h.after[k]),
              )
              .map((k) => (
                <p key={k}>
                  <b>{labels[k] || k}</b> {String(h.before[k] ?? "—")} →{" "}
                  {String(h.after[k] ?? "—")}
                </p>
              ))}
            <button
              className="jf-link"
              disabled={dirty || save.isPending}
              onClick={() => save.mutate(h.id)}
            >
              {copy(
                "Restaurar versão anterior a esta edição",
                "Restore before this edit",
              )}
            </button>
          </details>
        ))}
      </aside>
    </div>
  );
}

import StudioDesk from "./StudioDesk";
export default function Studio() {
  const { hash } = useParams();
  return hash ? <MovieStudio /> : <StudioDesk />;
}
function MovieStudio() {
  const copy = useCopy();
  const { hash } = useParams();
  const [params, set] = useSearchParams();
  const page = Number(params.get("page") || 0);
  const catalog = useQuery({
    queryKey: ["studio", params.toString()],
    queryFn: () =>
      apiClient.get<Catalog>("/studio/", Object.fromEntries(params)),
    enabled: !hash,
  });
  const editor = useQuery({
    queryKey: ["editor", hash],
    queryFn: () => apiClient.get<Editor>(`/studio/movies/${hash}/`),
    enabled: !!hash,
  });
  const active = hash ? editor : catalog;
  const issues = [
    ["total", copy("Filmes", "Films")],
    ["summary", copy("Sem sinopse", "Missing synopsis")],
    ["art", copy("Arte incompleta", "Missing art")],
    ["rating", copy("Sem nota", "Unrated")],
    ["media", copy("Revisar mídia", "Check media")],
  ];
  function change(key: string, value: string) {
    const next = new URLSearchParams(params);
    next.delete("page");
    next.set(key, value);
    set(next);
  }
  return (
    <div className="jf-page jf-studio" data-editing={!!hash}>
      <div className="jf-row">
        <Link className="jf-kicker" to={`/studio?${params}`}>
          {hash && <ArrowLeft size={17} />}{" "}
          {hash ? copy("Voltar ao Estúdio", "Back to Studio") : "JohnFLIX"}
        </Link>
        <Link className="jf-link" to="/studio?kind=ops">
          {copy("Operação", "Operations")} <ArrowRight size={17} />
        </Link>
      </div>
      <h1 className="jf-display">
        {hash && editor.data ? (
          String(
            editor.data.fields.title || copy("Editar ficha", "Edit details"),
          )
        ) : (
          <em>{copy("Estúdio", "Studio")}</em>
        )}
      </h1>
      {active.isPending ? (
        <div className="jf-load" />
      ) : active.isError ? (
        <ErrorState onRetry={() => active.refetch()} />
      ) : hash && editor.data ? (
        <Edit key={hash + editor.data.version} hash={hash} info={editor.data} />
      ) : (
        catalog.data && (
          <div className="workbench">
            <div className="jf-counts">
              {issues.map(([key, label]) => (
                <button
                  key={key}
                  aria-pressed={(params.get("issue") || "total") === key}
                  onClick={() => change("issue", key)}
                >
                  <strong>{catalog.data.counts[key]}</strong>
                  {label}
                </button>
              ))}
            </div>
            <div className="inventory">
              <form
                className="jf-prompt"
                onSubmit={(e) => {
                  e.preventDefault();
                  change(
                    "q",
                    String(new FormData(e.currentTarget).get("q") || ""),
                  );
                }}
              >
                <input
                  key={params.get("q")}
                  type="search"
                  name="q"
                  placeholder={copy("Buscar título", "Find title")}
                  defaultValue={params.get("q") || ""}
                />
                <button aria-label={copy("Buscar", "Search")}>
                  <Search size={18} />
                </button>
              </form>
              <div className="jf-list">
                {catalog.data.items.map((m) => (
                  <Link key={m.hash} to={`/studio/${m.hash}?${params}`}>
                    {m.cover && <img loading="lazy" alt="" src={m.cover} />}
                    <span>
                      {m.title}
                      <small>{yearOf(m.date)}</small>
                    </span>
                    <ArrowRight size={16} />
                  </Link>
                ))}
              </div>
              {!catalog.data.items.length && (
                <p>{copy("Nenhum filme encontrado.", "No titles found.")}</p>
              )}
              <div className="jf-controls mt-6">
                {page > 0 && (
                  <button
                    aria-label={copy("Página anterior", "Previous page")}
                    onClick={() => change("page", String(page - 1))}
                  >
                    ←
                  </button>
                )}
                {page + 1}
                {catalog.data.more && (
                  <button
                    aria-label={copy("Próxima página", "Next page")}
                    onClick={() => change("page", String(page + 1))}
                  >
                    →
                  </button>
                )}
              </div>
            </div>
          </div>
        )
      )}
    </div>
  );
}
