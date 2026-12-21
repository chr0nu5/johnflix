import { useQuery, useMutation, keepPreviousData } from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowUpRight,
  ChevronLeft,
  ChevronRight,
  Dices,
  Layers,
  MoveHorizontal,
  Orbit,
  Play,
} from "lucide-react";
import { motion, useReducedMotion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { apiClient } from "../lib/api";
import type { HomeMovie, SurprisePick } from "../lib/types";
import { playTarget, yearOf } from "../lib/utils";
import { ErrorState, EmptyState } from "./PageStates";
import { Art, Title, useCopy, useCatalogLabel } from "./Lume";

type Node = HomeMovie & { connections: string[]; affinity: number };
type Network = { center: HomeMovie | null; neighbors: Node[] };
const step = Math.PI / 4;
const spokes = [0, 4, 5, 1, 7, 3, 6, 2];

// Project an inclined ring around the focal title. The strongest links occupy
// the inner orbit. Depth changes both scale and the apparent distance.
function project(nodes: Node[], angle: number) {
  const best = Math.max(1, ...nodes.map((n) => n.affinity));
  return nodes.map((node, i) => {
    const a =
      (nodes.length === 8
        ? spokes[i] * step
        : (i * 2 * Math.PI) / nodes.length) + angle;
    const radius = 1 - 0.165 * Math.max(0, node.affinity / best);
    const x = Math.cos(a) * radius;
    const y = Math.sin(a) * radius;
    const z = y * 0.66 + x * 0.24;
    const scale = 1 / (1 - z * 0.14);
    return { x: 50 + 41 * x * scale, y: 49 + 36.8 * y * scale, z, scale, node };
  });
}

export function Constellation() {
  const [params, set] = useSearchParams();
  const lens = params.get("lens") || "";
  const hash = params.get("hash") || "";
  const copy = useCopy();
  const [trail, remember] = useState<HomeMovie[]>([]);
  const { data, isPlaceholderData, isError, refetch } = useQuery({
    queryKey: ["network", hash, lens, localStorage.getItem("hidden")],
    queryFn: () =>
      apiClient.get<Network>(
        "/discovery/network/",
        hash ? { hash, lens } : { lens },
      ),
    staleTime: 120000,
    placeholderData: keepPreviousData,
    retry: 1,
  });
  const center = data?.center;
  function go(key: string) {
    if (center) remember((old) => [...old.slice(-9), center]);
    set({ hash: key, lens }, { preventScrollReset: true });
  }
  function back() {
    const last = trail.at(-1);
    remember((old) => old.slice(0, -1));
    set(last ? { hash: last.hash, lens } : { lens }, {
      preventScrollReset: true,
    });
  }
  const random = useMutation({
    mutationFn: () => apiClient.get<SurprisePick>("/discovery/surprise/"),
    onSuccess: (r) => {
      if (r.pick) go(r.pick.hash);
    },
  });
  return (
    <main className="constellation">
      <header>
        <h1>
          {copy("Explorar", "Explore")}
          <em>.</em>
        </h1>
        <div>
          {(trail.length > 0 || hash) && (
            <button
              className="jf-round"
              aria-label={copy("Voltar", "Back")}
              onClick={back}
            >
              <ArrowLeft size={17} />
            </button>
          )}
          <button
            className="jf-round"
            onClick={() => random.mutate()}
            disabled={random.isPending}
          >
            <Dices size={17} />
            {copy("Surpreenda-me", "Surprise me")}
          </button>
          <select
            className="lf-lens"
            aria-label={copy("Afinidade", "Affinity")}
            value={lens}
            onChange={(e) =>
              set(
                { hash: center?.hash || hash, lens: e.target.value },
                { preventScrollReset: true },
              )
            }
          >
            <option value="">{copy("Afinidade", "Affinity")}</option>
            <option value="credit">{copy("Pessoas", "People")}</option>
            <option value="genre">{copy("Gênero", "Genre")}</option>
            <option value="period">{copy("Época", "Period")}</option>
            <option value="contrast">{copy("Contraste", "Contrast")}</option>
          </select>
          <Link className="jf-round" to="/explore?view=deck">
            <Layers size={16} />
            {copy("Cartas", "Cards")}
          </Link>
        </div>
      </header>
      {(random.isError || (random.isSuccess && !random.data.pick)) && (
        <p role="status">
          {copy("Sem sugestão desta vez.", "No pick this time.")}
        </p>
      )}
      {isError ? (
        <ErrorState onRetry={() => refetch()} />
      ) : !data ? (
        <div className="skeleton orbit-field" />
      ) : !center ? (
        <EmptyState />
      ) : (
        <div aria-busy={isPlaceholderData}>
          <Galaxy
            key={center.hash}
            center={center}
            nodes={data.neighbors}
            go={go}
          />
        </div>
      )}
    </main>
  );
}

function Galaxy({
  center,
  nodes,
  go,
}: {
  center: HomeMovie;
  nodes: Node[];
  go: (hash: string) => void;
}) {
  const copy = useCopy();
  const label = useCatalogLabel();
  const [angle, rotate] = useState(0);
  const [hover, highlight] = useState<number | null>(null);
  const drag = useRef<{ x: number; angle: number; id: number } | null>(null);
  const moved = useRef(false);
  const reduced = useReducedMotion();

  const angleRef = useRef(0);
  const active = hover ?? 0;
  const points = project(nodes, angle);
  const selected = nodes[active];
  const [list, setList] = useState(false);
  useEffect(() => {
    const hashes = [center, ...nodes]
      .filter((item) => item.type === "movie")
      .map((item) => item.hash);
    if (!hashes.length) return;
    const id = setTimeout(
      () =>
        apiClient
          .post("/signals/impressions/", { hashes, surface: "explore" })
          .catch(() => {}),
      700,
    );
    return () => clearTimeout(id);
  }, [center, nodes]);
  const raf = useRef(0);
  useEffect(() => () => cancelAnimationFrame(raf.current), []);
  function spin(target: number) {
    cancelAnimationFrame(raf.current);
    const from = angleRef.current;
    const start = performance.now();
    function tick(now: number) {
      const t = reduced ? 1 : Math.min(1, (now - start) / 570);
      angleRef.current = from + (target - from) * (1 - (1 - t) ** 3);
      rotate(angleRef.current);
      if (t < 1) raf.current = requestAnimationFrame(tick);
    }
    raf.current = requestAnimationFrame(tick);
  }
  function stepBy(dir: number) {
    spin(angleRef.current + step * dir);
  }
  const hint = copy(
    "Arraste para girar. Selecione uma cena para mudar o centro.",
    "Drag to rotate. Select a scene to recenter.",
  );
  return (
    <>
      <motion.div
        className="orbit-field"
        initial={reduced ? false : { opacity: 0.36, scale: 0.975 }}
        animate={{ opacity: 1, scale: 1 }}
        transition={{ duration: 0.52 }}
        tabIndex={0}
        role="group"
        aria-label={hint}
        onKeyDown={(e) => {
          if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
            e.preventDefault();
            stepBy(e.key === "ArrowLeft" ? -1 : 1);
          }
        }}
        onDragStart={(e) => e.preventDefault()}
        onPointerDown={(e) => {
          if (e.button !== 0) return;
          cancelAnimationFrame(raf.current);
          moved.current = false;
          drag.current = {
            id: e.pointerId,
            x: e.clientX,
            angle: angleRef.current,
          };
        }}
        onPointerMove={(e) => {
          const d = drag.current;
          if (!d || d.id !== e.pointerId) return;
          const dx = e.clientX - d.x;
          if (Math.abs(dx) < 6 && !moved.current) return;
          if (!moved.current) e.currentTarget.setPointerCapture(e.pointerId);
          moved.current = true;
          angleRef.current = d.angle + (dx * 4) / e.currentTarget.clientWidth;
          rotate(angleRef.current);
        }}
        onPointerCancel={() => {
          drag.current = null;
        }}
        onPointerUp={() => {
          if (moved.current) spin(Math.round(angleRef.current / step) * step);
          drag.current = null;
        }}
        onClickCapture={(e) => {
          if (moved.current && e.detail) {
            e.stopPropagation();
            e.preventDefault();
            moved.current = false;
          }
        }}
      >
        <div className="cosmos" aria-hidden="true">
          <Art item={center} eager />
        </div>
        <svg
          viewBox="0 0 1000 600"
          preserveAspectRatio="none"
          className="filaments"
          aria-hidden="true"
        >
          {Array.from({ length: 165 }, (_, i) => (
            <circle
              key={i}
              cx={(i * 217.345) % 1000}
              cy={300 + Math.sin(i * i) * 290}
              r={i % 7 === 1 ? 1.5 : 0.7}
              fill={i % 4 ? "#ffead489" : "#ff8f5acc"}
            />
          ))}
          {[0, 1, 2, 3, 4].map((i) => (
            <ellipse
              key={i}
              cx="500"
              cy="294"
              rx={266 + i * 48}
              ry={123 + i * 31}
              transform={`rotate(${(i - 2) * 7} 500 294)`}
              fill="none"
              stroke={i === 2 ? "#ffc8953d" : "#ffead71c"}
              strokeDasharray={i % 2 ? "2 5" : undefined}
            />
          ))}
          {points.map(({ x, y, node }, i) => {
            const path = `M500 294 Q ${250 + x * 5 + (y - 50) * 1.3} ${147 + y * 3 - (x - 50) * 1.1} ${x * 10} ${y * 6}`;
            return (
              <g key={node.hash} className={active === i ? "lit" : ""}>
                <path
                  d={path}
                  fill="none"
                  strokeWidth={active === i ? 2 : 1.3}
                  stroke={active === i ? "var(--fire)" : "#fed2aa66"}
                />
                {!reduced && (
                  <circle r={active === i ? 3 : 1.8} fill="#ffc08a">
                    <animateMotion
                      path={path}
                      dur={`${3 + i * 0.25}s`}
                      repeatCount="indefinite"
                    />
                  </circle>
                )}
              </g>
            );
          })}
        </svg>
        <div className="orbit-core">
          <Link to={playTarget(center)} aria-label={center.title}>
            <Art item={center} eager />
            <div>
              <span className="folio">
                {[
                  yearOf(center.date),
                  label(center.library || center.genre?.[0]?.name || ""),
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </span>
              <h2>
                <Title title={center.title} />
              </h2>
            </div>
            <i>
              <Play size={16} fill="currentColor" />
            </i>
          </Link>
        </div>
        {points.map(({ x, y, z, scale, node }, i) => (
          <button
            key={node.hash}
            className="satellite"
            data-lit={active === i}
            aria-label={node.title}
            style={{
              left: `${x}%`,
              top: `${y}%`,
              zIndex: active === i ? 9 : Math.round(z * 3) + 4,
              transform: `translate(-50%,-50%) scale(${scale})`,
            }}
            onFocus={() => highlight(i)}
            onMouseEnter={() => highlight(i)}
            onClick={() => go(node.hash)}
          >
            <span>
              <Art eager item={node} />
              <small>{String(i + 1).padStart(2, "0")}</small>
            </span>
            <strong>{node.title}</strong>
          </button>
        ))}
      </motion.div>
      <div className="orbit-console">
        <div>
          <button
            className="jf-round"
            aria-label={copy("Girar à esquerda", "Rotate left")}
            onClick={() => stepBy(-1)}
          >
            <ChevronLeft size={18} />
          </button>
          <MoveHorizontal size={17} />
          <button
            className="jf-round"
            aria-label={copy("Girar à direita", "Rotate right")}
            onClick={() => stepBy(1)}
          >
            <ChevronRight size={18} />
          </button>
        </div>
        {selected ? (
          <button className="orbit-caption" onClick={() => go(selected.hash)}>
            <Orbit size={21} />
            <span>
              <strong>{selected.title}</strong>
              <small>
                {selected.connections.map(label).join(" · ") ||
                  copy("Outro caminho", "Another path")}
              </small>
            </span>
            <ArrowUpRight size={17} />
          </button>
        ) : (
          <span>
            {copy(
              "Sem conexões para este título.",
              "No connections for this title.",
            )}
          </span>
        )}
        <button
          className="jf-link"
          aria-expanded={list}
          onClick={() => setList(!list)}
        >
          {copy("Ver conexões", "View connections")} · {nodes.length}
        </button>
      </div>
      <p className="orbit-hint">{hint}</p>
      {(list || nodes.length > 0) && (
        <div className="orbit-index" data-open={list}>
          {nodes.map((node, i) => (
            <button
              key={node.hash}
              onClick={() => go(node.hash)}
              onFocus={() => highlight(i)}
            >
              <span className="folio">{String(i + 1).padStart(2, "0")}</span>
              <Art item={node} />
              <div>
                <strong>{node.title}</strong>
                <small>{node.connections.map(label).join(" · ")}</small>
              </div>
              <ArrowUpRight size={17} />
            </button>
          ))}
        </div>
      )}
    </>
  );
}
