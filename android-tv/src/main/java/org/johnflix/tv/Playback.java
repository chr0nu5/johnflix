package org.johnflix.tv;

import android.net.Uri;
import android.os.SystemClock;
import android.view.*;
import android.widget.*;
import androidx.media3.common.*;
import androidx.media3.common.util.UnstableApi;
import androidx.media3.exoplayer.ExoPlayer;
import androidx.media3.ui.PlayerView;
import org.json.JSONObject;
import java.util.Collections;
import static org.johnflix.tv.Catalog.*;

@UnstableApi
final class Playback implements Player.Listener {
    private final Cinema host;
    private final Service api;
    private final JSONObject film;
    private final ExoPlayer player;
    private final PlayerView screen;
    private final LinearLayout prompt;
    private final TextView countdown, playNow;
    private final Runnable advance, exit;
    private final boolean programme;
    private final long start = SystemClock.elapsedRealtime();
    private long startup = -1, playingSince, played, savedAt;
    private boolean cancelled, closed, failed;
    private long lastProgress = -1;

    Playback(Cinema host, Service api, JSONObject film, boolean programme, boolean restart,
             Runnable advance, Runnable exit) {
        this.host = host;
        this.api = api;
        this.film = film;
        this.programme = programme;
        this.advance = advance;
        this.exit = exit;
        FrameLayout frame = new FrameLayout(host);
        host.setContentView(frame);
        screen = host.add(frame, new PlayerView(host), -1, -1);
        player = new ExoPlayer.Builder(host).build();
        player.setAudioAttributes(AudioAttributes.DEFAULT, true);
        player.setHandleAudioBecomingNoisy(true);
        screen.setPlayer(player);
        screen.setControllerShowTimeoutMs(3200);
        screen.requestFocus();
        prompt = host.add(frame, host.stack(false), -2, -2);
        FrameLayout.LayoutParams pos = (FrameLayout.LayoutParams) prompt.getLayoutParams();
        pos.gravity = Gravity.BOTTOM | Gravity.END;
        pos.setMargins(0, 0, host.px(42), host.px(76));
        prompt.setBackground(host.shape(0xf51a1919, 0xff44352e, 10));
        prompt.setPadding(host.px(17), host.px(15), host.px(12), host.px(9));
        countdown = host.folio(prompt, "");
        LinearLayout buttons = host.row(prompt);
        playNow = host.button(buttons, "Assistir agora", () -> { if (advance != null) advance.run(); });
        host.button(buttons, "Cancelar", this::dismiss);
        prompt.setVisibility(View.GONE);

        Uri source = Uri.parse(first(film, "media", "video", "video_url"));
        if (!allowed(source)) { host.main.post(() -> fail("Arquivo indisponível.")); return; }
        MediaItem.Builder item = new MediaItem.Builder().setUri(source);
        String track = first(film.optJSONObject("subtitle"), "url", "vtt");
        if (!track.isEmpty() && allowed(Uri.parse(track))) {
            MediaItem.SubtitleConfiguration caption = new MediaItem.SubtitleConfiguration.Builder(Uri.parse(track))
                    .setMimeType(MimeTypes.TEXT_VTT).setLanguage("pt").setSelectionFlags(C.SELECTION_FLAG_DEFAULT).build();
            item.setSubtitleConfigurations(Collections.singletonList(caption));
        }
        player.addListener(this);
        player.setMediaItem(item.build(), restart ? 0 : resume(film));
        player.prepare();
        player.play();
        host.main.post(tick);
    }

    private boolean allowed(Uri uri) {
        return "https".equals(uri.getScheme()) || (BuildConfig.DEBUG && "http".equals(uri.getScheme())
                && ("127.0.0.1".equals(uri.getHost()) || "10.0.2.2".equals(uri.getHost())));
    }
    private final Runnable tick = new Runnable() {
        public void run() {
            if (closed) return;
            long now = SystemClock.elapsedRealtime();
            if (player.isPlaying() && now - savedAt >= 10000) { save(); savedAt = now; }
            int seconds = (int) Math.ceil((player.getDuration() - player.getCurrentPosition()) / 1000d);
            if (advance != null && !cancelled && seconds > 0 && seconds <= 20 && player.getDuration() > 0) {
                countdown.setText((programme ? "PRÓXIMO ATO" : "PRÓXIMO EPISÓDIO") + (seconds <= 10 ? "   /   " + seconds + " s" : ""));
                if (prompt.getVisibility() != View.VISIBLE) {
                    screen.hideController();
                    prompt.setVisibility(View.VISIBLE);
                    playNow.requestFocus();
                }
            } else if (prompt.isShown()) { prompt.setVisibility(View.GONE); screen.requestFocus(); }
            host.main.postDelayed(this, 350);
        }
    };

    boolean dismiss() {
        if (!prompt.isShown()) return false;
        cancelled = true;
        prompt.setVisibility(View.GONE);
        screen.requestFocus();
        return true;
    }
    boolean keys(KeyEvent event) {
        if (closed || prompt.isShown()) return false;
        return screen.dispatchKeyEvent(event);
    }
    @Override public void onPlaybackStateChanged(int state) {
        if (state == Player.STATE_ENDED && !closed) {
            prompt.setVisibility(View.GONE);
            host.main.post(() -> {
                if (!closed) { if (advance != null && !cancelled) advance.run(); else exit.run(); }
            });
        }
    }
    @Override public void onIsPlayingChanged(boolean active) {
        long now = SystemClock.elapsedRealtime();
        if (playingSince > 0) played += now - playingSince;
        playingSince = active ? now : 0;
        if (active && startup < 0) { startup = now - start; savedAt = now; }
        if (!active && !closed) save();
    }
    @Override public void onPlayerError(PlaybackException error) { fail("Não foi possível reproduzir este vídeo."); }
    private void fail(String reason) {
        if (closed) return;
        failed = true;
        prompt.setVisibility(View.GONE);
        host.notice(reason);
        host.main.post(() -> { if (!closed) exit.run(); });
    }
    private void save() {
        long seconds = player.getCurrentPosition() / 1000;
        if (seconds <= 0 || startup < 0 || seconds == lastProgress) return;
        lastProgress = seconds;
        host.worker.execute(() -> {
            try { api.request("/movies/progress/", new JSONObject().put("hash", key(film)).put("time", seconds)); }
            catch (Exception ignored) { /* Playback is independent of progress reporting. */ }
        });
    }
    void pause() { if (!closed) player.pause(); }
    void close() {
        if (closed) return;
        closed = true;
        host.main.removeCallbacks(tick);
        save();
        if (playingSince > 0) played += SystemClock.elapsedRealtime() - playingSince;
        player.removeListener(this);
        screen.setPlayer(null);
        player.release();
        if (played > 0 || failed) host.worker.execute(() -> {
            try {
                JSONObject report = new JSONObject().put("hash", key(film)).put("client", "Android TV")
                        .put("played_ms", played).put("failed", failed).put("surface", programme ? "matinee" : "other");
                if (startup >= 0) report.put("startup_ms", startup);
                api.request("/cinema/quality/", report);
            } catch (Exception ignored) { /* Metrics are best-effort. */ }
        });
    }
}
