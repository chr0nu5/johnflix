/** Shared API payload types (contract ported from the legacy app + P1 additions). */

export interface Paginated<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

/** Page-number pagination used by /contents/all/ and /contents/:hash/media/all/. */
export interface PagePaginated<T> {
  results: T[];
  count: number;
  page: number;
  total_pages: number;
  has_next: boolean;
  has_previous?: boolean;
}

export interface GenreTag {
  hash: string;
  name: string;
  cover?: string | null;
}

export interface ProgressInfo {
  time: number;
  duration: number;
}

export interface PreviewEpisode {
  hash: string;
  media?: string | null;
  cover?: string | null;
  duration?: number;
}

/** Item shape produced by serialize_home_movie (home feed, discovery, browse). */
export interface HomeMovie {
  library?: string;
  series?: string;
  media?: string | null;
  video_url?: string | null;
  hash: string;
  title: string;
  cover: string | null;
  backdrop?: string | null;
  video?: string | null;
  duration?: number;
  date?: string | null;
  genre?: GenreTag[];
  tag?: GenreTag[];
  description?: string | null;
  tagline?: string | null;
  tmdb_rating?: number | null;
  tmdb_votes?: number | null;
  is_watchlist?: boolean;
  progress?: ProgressInfo | null;
  reason?: string;
  reason_tag?: string;
  score?: number;
  deck_reason?: string;
  /** Present on series-like items in some rails. */
  first_episode_hash?: string | null;
  /** Episode that should resume from a continue-watching rail. */
  preview_episode?: PreviewEpisode | null;
  type?: string;
  name?: string;
}

export interface HomePlaylist {
  hash: string;
  name: string;
  movies: HomeMovie[];
}

export interface HomeRails {
  recently_added: HomeMovie[];
  continue_watching: HomeMovie[];
  recommended: HomeMovie[];
  playlists: HomePlaylist[];
}

export interface ExtraRail {
  id: string;
  title: string;
  items: HomeMovie[];
  see_all?: string;
  total?: number;
}

export interface CoverageLibrary {
  key: string;
  label: string;
  seen: number;
  total: number;
  pct: number;
}

export interface HomeCoverage {
  overall: { seen: number; total: number; pct: number };
  libraries: CoverageLibrary[];
  least_explored_genres?: {
    hash: string;
    name: string;
    seen: number;
    total: number;
    pct: number;
  }[];
}

export interface HomeFeed {
  version: string;
  generated_at: string;
  hero?: HomeMovie | null;
  rails: HomeRails;
  extra_rails?: ExtraRail[];
  coverage?: HomeCoverage | null;
}

export interface SubtitleInfo {
  id?: number;
  url?: string | null;
  language?: string | null;
  time_offset?: number;
}

export interface AudioTrackInfo {
  id: number;
  language: string;
  label: string;
  url: string;
  time_offset: number;
}

export interface PlayerProgress {
  time: number;
  volume?: number;
  speed?: number;
}

export interface RelatedRef {
  hash: string;
  title?: string;
  name?: string;
  cover?: string | null;
  number?: number;
  season?: number;
  year?: string | number | null;
}

/** GET /movies/:hash/ detail (player). */
export interface MovieDetail {
  hash: string;
  title: string;
  media: string;
  cover?: string | null;
  backdrop?: string | null;
  duration?: number;
  description?: string | null;
  date?: string | null;
  genre?: GenreTag[];
  tag?: GenreTag[];
  subtitle?: SubtitleInfo | null;
  audio_tracks?: AudioTrackInfo[];
  progress?: PlayerProgress | null;
  next_movie?: RelatedRef | null;
  previous_movie?: RelatedRef | null;
  playlist?: { hash: string; name: string } | null;
  tmdb_rating?: number | null;
  tmdb_votes?: number | null;
  budget?: number | null;
  revenue?: number | null;
  is_watchlist?: boolean;
}

/** GET /episodes/:hash/ detail (player). */
export interface EpisodeDetail {
  hash: string;
  title: string;
  media: string;
  cover?: string | null;
  duration?: number;
  number?: number;
  season?: { hash?: string; number?: number; name?: string } | number | null;
  media_info?: {
    hash: string;
    name?: string;
    title?: string;
    cover?: string | null;
  } | null;
  next_episode?: RelatedRef | null;
  previous_episode?: RelatedRef | null;
  subtitle?: SubtitleInfo | null;
  audio_tracks?: AudioTrackInfo[];
  progress?: PlayerProgress | null;
  genre?: GenreTag[];
  is_watchlist?: boolean;
}

export interface UserProfile {
  id?: number;
  username: string;
  email?: string;
  first_name?: string;
  last_name?: string;
  is_superuser: boolean;
}

export interface ContentMenuItem {
  hash: string;
  name: string;
}

export interface ContentSummary {
  hash: string;
  name: string;
  cover?: string | null;
  media_count?: number;
}

export interface MediaSummary {
  hash: string;
  type?: "media";
  name?: string;
  title?: string;
  cover?: string | null;
  backdrop?: string | null;
  description?: string | null;
  date?: string | null;
  is_watchlist?: boolean;
  continue_watching?: MediaResume | null;
}

export interface MediaResume {
  episode_hash: string;
  episode_title: string;
  season_number: number;
  episode_number: number;
  current_time: number;
  duration: number;
  progress: number;
}

export interface SeasonInfo {
  hash: string;
  number: number;
  name?: string;
  hidden?: boolean;
}

export interface EpisodeSummary {
  hash: string;
  title: string;
  number?: number;
  cover?: string | null;
  duration?: number;
  progress?: number | null;
  current_time?: number | null;
  is_watchlist?: boolean;
}

/** GET /search/ result item — movies, episodes, media or contents. */
export interface SearchItem extends HomeMovie {
  type?: string;
}

export interface UserPlaylist {
  hash: string;
  name: string;
  movies: HomeMovie[];
  series?: HomeMovie[];
  created_date?: string;
}

export interface DynamicCollection {
  id: string;
  title: string;
  items: HomeMovie[];
  see_all?: string;
  total: number;
}

export interface ProfileActivityItem {
  hash: string;
  type: "movie" | "episode";
  title: string;
  subtitle: string;
  cover?: string | null;
  backdrop?: string | null;
  url: string;
  progress: ProgressInfo;
  watched_at: string;
}

export interface ProfileActivity {
  results: ProfileActivityItem[];
  summary: {
    titles_started: number;
    completed: number;
    series_started: number;
  };
}

export interface PhotoGallerySummary {
  hash?: string;
  id?: number;
  title: string;
  cover?: string | null;
  views?: number;
  photos?: PhotoItem[];
  photo_count?: number;
}

export interface PhotoItem {
  id: number;
  photo: string;
  hidden?: boolean;
}

export interface PhotoGalleryDetail extends PhotoGallerySummary {
  photos: PhotoItem[];
}

/* ---- P1 discovery contract ---- */

export type SuggestionType =
  | "movie"
  | "episode"
  | "media"
  | "content"
  | "genre"
  | "tag";

export interface SearchSuggestion {
  type: SuggestionType;
  hash: string;
  title: string;
  subtitle?: string;
  cover?: string | null;
  /** Always present: the backend builds the destination for every type. */
  url: string;
}

export interface ExploreDeck {
  deck: HomeMovie[];
}

export interface SurprisePick {
  pick: HomeMovie;
  reason: string;
  reason_tag?: string;
}

export interface BrowseRailPage {
  id: string;
  title: string;
  results: HomeMovie[];
  count: number;
  page: number;
  total_pages: number;
}

export interface SignalPayload {
  type: string;
  hash: string;
  value?: number;
  metadata?: Record<string, unknown>;
}

/* ---- GET /config/ ---- */

export interface SiteConfig {
  brand: {
    name: string;
    tagline: string;
    logo_url: string | null;
    icon_url: string | null;
  };
  theme: {
    primary_color: string;
    accent_color: string;
  };
  agent: {
    name: string;
    enabled: boolean;
  };
  locales: {
    default: string;
    available: string[];
  };
  features: Record<string, boolean>;
  cdn_base: string;
}
