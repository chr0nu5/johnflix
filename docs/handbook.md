# JohnFLIX handbook

[Back to JohnFLIX](../README.md) · [Try the demo](../README.md#try-a-screening) · [Build images](../README.md#docker-images) · [Operations](operations.md)

Start with [Docker Compose](#with-docker) for a persistent local installation. For an existing server, review the [migration and rollback guide](operations.md) and the [release checklist](validation.md) before changing versions.

## Table of contents

- [What JohnFLIX is](#what-johnflix-is)
- [Feature tour](#feature-tour)
- [Architecture](#architecture)
- [Quick start](#quick-start)
- [Configuration](#configuration)
- [White-labelling](#white-labelling)
- [Hidden mode](#hidden-mode)
- [The media pipeline](#the-media-pipeline)
- [HLS transcoding](#hls-transcoding)
- [The AI agent](#the-ai-agent)
- [API overview](#api-overview)
- [Management commands](#management-commands)
- [Development](#development)
- [Testing](#testing)
- [License](#license)

---

## What JohnFLIX is

JohnFLIX indexes films, series, anime, courses and photo galleries you supply. The React web app, [Apple TV](../apple-tv/README.md), [Android TV](../android-tv/README.md), [Samsung Tizen and LG webOS](../smart-tv/README.md) use the same Django API for the catalogue, lists and playback progress. Studio lets curators edit the catalogue and review changes.

New imports produce a single progressive MP4 at the source resolution. Existing HLS playlists remain playable. Branding, languages and optional provider settings are configurable per deployment.

## Feature tour

### Screenings and curation

- **Matinê** pairs an opening with a feature. Save a ticket in the diary to keep the selected titles. Export a recipe to share the rules across servers.
- **Rooms** support a two-person ballot or a handoff to the TV. The ballot returns the intersection of both selections. A TV handoff requires the same account and expires in ten minutes.
- **Studio** supports catalogue filters, batch relationships, versioned edits, storage checks, import receipts and operational metrics.

See the [Cinema and Studio contracts](cinema-api.md) for request fields, limits and conflict handling.

### Library & playback

- The hierarchy is `Content → Media → Season → Episode`. Movies and photo collections can stand alone.
- The web player supports VTT/SRT subtitles, admin timing adjustments, synchronised audio tracks, picture-in-picture across pages, keyboard shortcuts and double-tap seeking. It offers a quality menu for HLS streams, an X-Ray panel on pause, resume and automatic playback of the next episode or playlist item.
- Watch progress, watchlist, private playlists, curated public playlists.

### Discovery

| Endpoint | What it answers |
|---|---|
| `/discovery/network/` | Related titles by affinity, credit, genre, period or contrast |
| `/discovery/session/` | Picks that match a time limit, exclusions, language and viewing history |
| `/discovery/coverage/` | How much of each library and genre you have actually explored |
| `/discovery/explore/` | A stratified deck of unseen titles (by genre and decade) |
| `/discovery/surprise/` | One pick, with a reason, stable for the day |
| `/discovery/hidden-gems/` | Well-rated titles almost nobody has opened |
| `/browse/<rail_id>/` | The paginated "see all" for any rail |

Deck likes and skips feed straight back into ranking as behavioural signals.

### Search

PostgreSQL full-text search uses `tsvector`, a GIN index and `unaccent`. A trigram pass recovers typos. `GET /search/suggest/` powers the ⌘K command palette. Run `python manage.py index_dialogue` to index completed public AI subtitle tracks, up to 100 titles per run by default. Add `--cdn` to include public VTT files. Search the index with `GET /cinema/scenes/`.

### Recommendations

Ranking combines collaborative and content-based recommendations with freshness and popularity. Completed watches, watchlist additions, likes and skips contribute signals with a 30-day half-life.

### Media processing

The importer reads filenames and embedded tags, recognises episodes and anime, looks up TMDB metadata when configured, extracts artwork, attaches subtitles and audio tracks, and publishes to S3-compatible storage.

### Internationalisation

The web app uses i18next and supports English and Brazilian Portuguese per user. The backend advertises the available locales.

---

## Architecture

```
                        ┌─────────────────────────────┐
   Browser ────────────►│  Frontend (React 19 + Vite) │
                        │  Tailwind 4 · react-query   │
                        │  zustand · hls.js · i18next │
                        └──────────────┬──────────────┘
                                       │ REST + SSE
                        ┌──────────────▼──────────────┐
                        │  Backend (Django 5.2 + DRF) │
                        │  JWT · drf-spectacular      │
                        └──┬─────────┬────────┬───────┘
                           │         │        │
              ┌────────────▼──┐  ┌───▼────┐  ┌▼─────────────────┐
              │ Postgres 16+  │  │ Redis  │  │ S3-compatible    │
              │ FTS + trigram │  │ cache  │  │ object storage   │
              └───────────────┘  │ broker │  └──────────────────┘
                                 └───┬────┘
                        ┌────────────▼─────────────┐
                        │ Celery workers + beat    │
                        │ ingest · TMDB · AI subs  │
                        └────────────┬─────────────┘
                                     │
                             ┌───────▼────────┐
                             │ ffmpeg/ffprobe │
                             └────────────────┘
```

### Backend layout

| Path | Responsibility |
|---|---|
| `core/models.py` | Catalogue, progress, playlists, interaction signals, AI subtitle tracks |
| `core/visibility.py` | **Shared visibility rules for hidden mode** |
| `core/search.py` | Ranked SQL union, trigram fallback, suggestions |
| `core/cinema.py`, `core/studio.py` | Screenings, diary, rooms and editorial operations |
| `core/discovery.py` | Coverage, explore deck, surprise, gems, vault, roulette, collections, rails |
| `core/recommendation.py` | Hybrid ranker reading interaction signals |
| `core/views.py` | Catalogue and user REST endpoints |
| `core/tasks.py` | Celery tasks for TMDB enrichment, ingest orchestration, AI subtitles |
| `core/management/commands/media_pipeline.py` | The ingest pipeline |
| `core/management/commands/transcode_hls.py` | Manual HLS backfill |
| `agent/llm.py`, `agent/tools.py`, `agent/views.py` | AI client, 20 tools, chat + SSE endpoints |
| `shared/media.py` | `media_url()` — the only place that builds public asset URLs |
| `shared/helper.py` | S3-compatible upload, frame extraction |

### Frontend layout

| Path | Responsibility |
|---|---|
| `src/lib/api.ts` | Axios client, JWT refresh queue, automatic `hidden` param |
| `src/lib/config.tsx` | Fetches `/config/` at boot, applies brand/theme at runtime |
| `src/pages/Cinema.tsx`, `src/pages/Studio.tsx` | Screenings and catalogue management |
| `src/pages/Player.tsx` + `src/hooks/` | Player decomposed into focused hooks |
| `src/components/pip/` | Global picture-in-picture provider and window |
| `src/components/CommandPalette.tsx` | ⌘K search palette |
| `src/components/AstraAgent.tsx` | Streaming AI chat panel |
| `src/styles/tokens.css` | Design tokens as CSS variables |
| `src/i18n/` | Translation bundles, split per feature scope |

---

## Quick start

### With Docker

From the repository root, copy both templates for a **new** installation. If you already have local files, edit them in place.

```sh
cp .env.example .env
cp backend/.env.example backend/.env
chmod 600 .env backend/.env
```

1. Set `POSTGRES_PASSWORD` in `.env` ([Compose template](../.env.example)). In `backend/.env` ([backend template](../backend/.env.example)), set `DATABASE_URL` using the same database and user, and URL-encode the password.
2. Set a stable random `SECRET_KEY`, fill in `DJANGO_SUPERUSER_*` for the first admin and check the allowed hosts and origins. Configure storage and the CDN before importing media.
3. Start the stack, wait for database migrations to finish, then create the administrator.

```sh
make up
docker compose ps
make admin
```

Remove the bootstrap credentials from the runtime configuration after creating the account. The [web app](http://localhost:3000), [API](http://localhost:8000/config/), [API docs](http://localhost:8000/docs/) and [Django admin](http://localhost:8000/admin/) use the default local ports. Run `make help` for all targets.

### Without Docker

Install Python 3.11+, Node.js 22, PostgreSQL 16+, Redis 7, FFmpeg 6+ and libmagic. Export the values in [the backend template](../backend/.env.example) into your backend process environment. Use local addresses for PostgreSQL and Redis instead of Compose service names. The Django process reads environment variables directly.

Start Django from the repository root with a dedicated development database.

```sh
cd backend
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python manage.py migrate
.venv/bin/python manage.py createsuperuser
.venv/bin/python manage.py runserver
```

In a second terminal, start the web app from the repository root. The API defaults to `http://localhost:8000`.

```sh
cd frontend
npm ci
npm run dev
```

> The search migration uses `pg_trgm` and `unaccent`. If your database role cannot create extensions, enable both on the database before migrating.

---

## Configuration

Django reads environment variables and an optional read-only agent file. See [the annotated template](../backend/.env.example) for all settings.

| Variable | Purpose |
|---|---|
| `SECRET_KEY` | Django secret. **Set it explicitly** — the fallback is random per boot and would invalidate all JWTs on restart. |
| `DEBUG`, `DJANGO_ALLOWED_HOSTS` | Disable debug in production and allow your hostnames explicitly. |
| `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS` | Space- or comma-separated origin lists. |
| `DATABASE_URL`, `REDIS_URL` | Connection strings. |
| `CACHE_KEY_PREFIX` | Namespaces every cache key (default `nova`). |
| `S3_BUCKET_URL`, `S3_BUCKET`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | Object storage (Backblaze B2, AWS S3, MinIO…). |
| `MEDIA_CDN_BASE` | Public asset base URL. Defaults to `https://$S3_BUCKET_URL/$S3_BUCKET`. Override to front it with a CDN. |
| `TMDB_API_KEY` | Metadata enrichment. Unset ⇒ enrichment is skipped gracefully. |
| `CONTENT_HASH_TVSHOWS`, `CONTENT_HASH_ANIME` | Pin existing series and anime libraries before upgrading. Blank values reuse or create public TV Shows and Animes libraries. An invalid explicit hash stops that import. |
| `MEDIA_PIPELINE_OUTPUT` | Legacy setting, ignored by the importer. |
| `HLS_RENDITIONS` | Quality ladder for the manual HLS command only. |
| `AGENT_API_KEY`, `AGENT_BASE_URL`, `AGENT_MODEL`, `AGENT_NAME` | Astra provider and display name. An explicitly empty key disables remote chat unless the server file supplies a key. |
| `OPENAI_KEY` | Whisper-based AI subtitle generation (separate from the chat agent). |

---

## White-labelling

Brand settings are applied at **runtime**. The API origin is a separate web build setting.

1. **Environment** — `BRAND_NAME`, `BRAND_TAGLINE`, `BRAND_LOGO_URL`, `BRAND_ICON_URL`, `AGENT_NAME`.
2. **Database** — the `SiteConfig` singleton in Django admin overrides any of the above, plus theme colours, default locale, available locales and feature flags. No redeploy.
3. **Frontend** — `GET /config/` (public, unauthenticated) is fetched at boot and drives CSS variables, `document.title`, the favicon and the agent's display name.

```json
{
  "brand":    { "name": "JohnFLIX", "tagline": "Cinema no seu tempo", "logo_url": "", "icon_url": "" },
  "theme":    { "primary_color": "", "accent_color": "" },
  "agent":    { "name": "Astra", "enabled": true },
  "locales":  { "default": "en", "available": ["en", "pt-BR"] },
  "features": { "photos": true },
  "cdn_base": "https://cdn.example.com/nova"
}
```

---

## Hidden mode

Hidden mode isolates private titles. Regular accounts cannot see them. A superuser browsing in hidden mode sees only hidden titles.

- Use the helpers in `core/visibility.py` to enforce catalogue access.
- An object is *effectively hidden* when its own flag is set **or any ancestor's** is (`Episode → Season → Media → Content`).
- Reads are exclusive to the active mode. Regular users can only reference public objects when writing progress or playlist entries.
- Requests for invisible titles return **404** to avoid disclosing their existence.
- A superuser types `hidden` + <kbd>Enter</kbd> outside input fields to switch modes and `normal` + <kbd>Enter</kbd> to return. The server verifies superuser access independently of the client’s `?hidden=true` flag.
- `core/tests_hidden_matrix.py` asserts the whole endpoint × role × object matrix. **Run it before every merge.**

---

## The media pipeline

Configure object storage and use a dedicated inbox outside the checkout. Mount it in the worker and scheduler at the path in `MEDIA_PIPELINE_SOURCES` (default `/app/convert`). The importer classifies, converts, enriches and publishes files from this directory.

### Inbox lifecycle

**The example configuration keeps originals.** Set `MEDIA_CONSUME_INPUTS=true` only for a dedicated inbox. Existing deployments with no such variable retain their consume-on-success behavior. The scanner checks stability for each file. The worker processes a private temporary copy, verifies that the MP4 has the source dimensions, then checks the uploaded size and source fingerprint in object storage. It removes the unchanged input only after the database commit. It also removes successfully linked audio and subtitle files. Failed or unconfirmed inputs stay available for retry.

Movies are matched by SHA-256 of the original bytes within each library. With consumption enabled, a verified duplicate is removed even if renamed. Separate public and hidden entries can share a single new video object. The stable object key allows a retry after a database failure to reuse the upload. Keep `SECRET_KEY` stable. Covers, storyboards, subtitles and audio are separate assets.

Persist `MEDIA_PIPELINE_SCAN_STATE_DIR` outside the inbox. Existing completed inputs with unchanged receipts are protected from cleanup. Use `python manage.py media_pipeline --verify` for a dry run. For manual archiving, an explicit `--archive-dir` outside the inbox moves successful primary files and keeps skipped duplicates.

### Layout

The importer recognises this optional directory layout.

```
convert/
├── movies/
├── tvshows/
├── anime/
├── photos/<album>/
└── hidden/           # imported with hidden=true
```

Otherwise filenames are classified automatically (`S01E02`, `1x02`, fansub patterns, …). Sidecar `.srt`/`.vtt` and audio files beside a video attach to it. Orphans are matched against existing episodes.

---

## HLS transcoding

Existing HLS titles keep their playlists and quality menu. New imports always produce one progressive MP4, even if a legacy deployment still sets `MEDIA_PIPELINE_OUTPUT=hls`.

Backfills are optional and generate additional video objects. Preview the changes first.

```bash
python manage.py transcode_hls --all --dry-run
```

To backfill one title, set `MOVIE_HASH` to its identifier and run `python manage.py transcode_hls --hash "$MOVIE_HASH"`. To request a specific ladder for all titles, use `python manage.py transcode_hls --all --renditions 1080,720`.

The original MP4 is never deleted, so a backfill is reversible.

---

## The AI agent

Astra handles time limits, exclusions, library commands and rewinding locally. Richer conversation is optional. The server selects tools by intent, validates catalogue access and limits the conversation window. Remote chat uses `gpt-6-luna` by default. Pricing assumptions, usage accounting and alternatives are described in the [operator guide](operations.md). Any text and public catalogue context sent through a configured provider leave the server. Keep private libraries in hidden mode.

For local commands only, leave `AGENT_API_KEY` explicitly empty and omit the private provider file. If the variable is absent, legacy installations can inherit a key from `OPENAI_API_KEY` or `OPENAI_KEY`. Without credentials `/config/` reports remote chat disabled and remote chat endpoints respond with 503. To enable paid chat, mount the private configuration described in the guide. Subtitle generation has its own switch and billing.

### Endpoints

| Method | Path | Notes |
|---|---|---|
| `POST` | `/agent/chat/` | JSON response with `{conversation_id, message, navigate_to?}` |
| `POST` | `/agent/chat/stream/` | SSE events include `tool_call` → `navigate` → `token`… → `done` |
| `POST` | `/agent/player-context/heartbeat/` | Tells the agent what you are watching |
| `GET` | `/agent/history/[<id>/]` | Conversation list / transcript |

### Tools

- **Search & browse** — `advanced_search`, `fuzzy_search_catalog`, `fuzzy_search_movies`, `search_shows`, `search_series`, `search_genres`, `search_tags`, `find_by_person`, `navigate_to`
- **Discovery** — `surprise_me`, `get_hidden_gems`, `get_coverage_stats`, `get_explore_deck`
- **Context & stats** — `get_current_movie_info`, `get_watch_stats`, `get_series_progress`, `compare_movies`
- **Curation** — `create_playlist`, `smart_watchlist`, `mood_recommendation`

The system prompt uses the configured brand and agent name. When AI subtitles are enabled, the player polls for completed tracks.

---

## API overview

For the shell examples in the generated API reference, set `AUTH_HEADER` in the current shell to the Authorization header with the Bearer token obtained at login. Leave the value out of your shell history and shared logs.

[API Lume, migração e miniaturas do player (pt-BR)](api-lume.md)

Interactive schema at **`/docs/`** (OpenAPI 3 via drf-spectacular).

Use `POST /auth/login/` to get `access` and `refresh` tokens. Refresh at `POST /auth/refresh/`. Access tokens last 30 days and refresh tokens last 365 days. The frontend queues requests during refresh.

The web API client adds `hidden=true|false` on reads. The server only honours `true` for superusers.

| Group | Endpoints |
|---|---|
| Public | `GET /config/` |
| Catalogue | `/movies/`, `/movies/{hash}/`, `/episodes/{hash}/`, `/media/{hash}/`, `/media/{hash}/seasons/`, `/media/{hash}/seasons/{n}/episodes/`, `/contents/…`, `/genres/`, `/tags/`, `/photo-galleries/` |
| Home & feeds | `/home/feed/` (rails + `extra_rails` + `coverage`), `/movies/recently-added/`, `/movies/recommended/`, `/movies/continue-watching/` |
| Search | `/search/`, `/search/suggest/` |
| Discovery | `/discovery/libraries/`, `/discovery/network/`, `/discovery/session/`, `/discovery/coverage/`, `/discovery/explore/`, `/discovery/surprise/`, `/discovery/hidden-gems/`, `/browse/{rail_id}/` |
| Signals | `POST /signals/`, `POST /signals/impressions/` |
| Screening | `GET /screening/{hash}/`, `POST /screening/{hash}/`, `GET /favorites/` |
| User | `/profile/`, `/watchlist/`, `POST /movies/progress/`, `/user/playlists/…` |
| Subtitles | `POST /subtitles/adjust-offset/`, `/movies\|episodes/{hash}/subtitle-realtime/` |
| Cinema and Studio | [Programmes, rooms, dialogue, diary, metrics and editing](cinema-api.md) |
| Agent | [Chat, history and player context](#endpoints) |

---

## Management commands

| Command | What it does |
|---|---|
| `media_pipeline [--verify] [--source DIR] [--skip-metadata]` | Ingest. `--verify` is a full dry run. |
| `index_dialogue [--hash H] [--limit N] [--cdn] [--refresh]` | Build the dialogue index from subtitle cues. |
| `build_storyboard --hash H --source FILE [--dry-run]` | Attach a missing timeline preview sheet from a local video. |
| `transcode_hls --hash H \| --all [--dry-run] [--renditions …]` | Manual HLS backfill. Never automatic. |
| `media_cleanup --status \| --clean-tmp \| --clean-convert \| --clean-all [--dry-run]` | Reclaim working directories. |
| `createsuperuser --noinput` | Uses `DJANGO_SUPERUSER_*`. |

---

## Development

```bash
# Backend
cd backend
.venv/bin/python manage.py check
.venv/bin/python manage.py makemigrations --check --dry-run

# Frontend
cd ../frontend
npm ci
npm run build
```

Follow PEP 8 with a 120-column limit. Use strict TypeScript and i18next for user-facing strings. Build asset URLs with `media_url()` on the server and use absolute URLs on the client. See [Contributing](../CONTRIBUTING.md) for review guidance.

---

## Testing

```bash
cd backend && .venv/bin/python manage.py test core agent
```

The test runner uses SQLite, a dummy cache and eager Celery. For PostgreSQL-specific behaviour such as full-text search, also verify against a dedicated PostgreSQL database.

| Suite | Covers |
|---|---|
| `core.tests_hidden_matrix` | endpoint × role × object visibility matrix |
| `core.tests_visibility` | the enforcement module itself, including parental chains |
| `core.tests_search` | search shape parity, filters, orderings, suggestions |
| `core.tests_discovery` | determinism, stratification, signals, coverage maths |
| `core.tests_wiring` | route resolution, auth, contract keys, feed compatibility |
| `core.tests_hls` | ladder building, playlist rewriting, master playlist |
| `core.tests_media_pipeline_autoscan` | scan stability, locks, dispatch |
| `agent.tests` | tool dispatch, chat compatibility, SSE event order |

---

## License

MIT — see [LICENSE](../LICENSE).

Optional metadata and images come from [TMDB](https://www.themoviedb.org/). This product uses the TMDB API but is not endorsed or certified by TMDB.
