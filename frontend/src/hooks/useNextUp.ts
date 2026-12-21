import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router";

import type { EpisodeDetailFull, MovieDetailFull } from "./useMediaContent";

const PROMPT_SECONDS = 20;
const COUNTDOWN_START = 10;

/** Follow the media clock. Pausing, buffering and speed changes need no extra timer. */
export function useNextUp({
  movie,
  episode,
  hash,
}: {
  movie: MovieDetailFull | null;
  episode: EpisodeDetailFull | null;
  hash: string | undefined;
}) {
  const navigate = useNavigate();

  const [showEpisodePrompt, setShowEpisodePrompt] = useState(false);
  const [autoPlayCountdown, setAutoPlayCountdown] = useState<number | null>(
    null,
  );
  const [showMovieTimer, setShowMovieTimer] = useState(false);
  const [movieCountdown, setMovieCountdown] = useState(COUNTDOWN_START);
  const dismissed = useRef(false);

  const reset = useCallback(() => {
    setShowEpisodePrompt(false);
    setShowMovieTimer(false);
    setAutoPlayCountdown(null);
    setMovieCountdown(COUNTDOWN_START);
  }, []);

  useEffect(() => {
    dismissed.current = false;
    reset();
  }, [hash, reset]);

  const handleTime = useCallback(
    (time: number, duration: number) => {
      if (!Number.isFinite(duration) || duration <= 0 || dismissed.current)
        return;
      const left = Math.max(0, Math.ceil(duration - time));
      setShowEpisodePrompt(!!episode?.next_episode && left <= PROMPT_SECONDS);
      setAutoPlayCountdown(left <= COUNTDOWN_START ? left : null);
      setShowMovieTimer(!!movie?.next_movie && left <= COUNTDOWN_START);
      setMovieCountdown(left);
    },
    [episode, movie],
  );

  const handleEnded = useCallback(() => {
    const next = episode?.next_episode || movie?.next_movie;
    if (!dismissed.current && next)
      navigate(`/player/${next.hash}`, { state: { continuing: true } });
  }, [episode, movie, navigate]);

  const cancel = useCallback(() => {
    dismissed.current = true;
    reset();
  }, [reset]);

  return {
    showEpisodePrompt,
    autoPlayCountdown,
    showMovieTimer,
    movieCountdown,
    handleTime,
    handleEnded,
    cancelEpisodePrompt: cancel,
    cancelMovieTimer: cancel,
  };
}
