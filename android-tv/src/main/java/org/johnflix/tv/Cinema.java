package org.johnflix.tv;

import android.net.Uri;
import android.os.Bundle;
import android.text.InputType;
import android.view.*;
import android.widget.*;
import org.json.*;
import java.util.*;
import java.util.concurrent.Callable;
import static android.view.ViewGroup.LayoutParams.*;
import static org.johnflix.tv.Catalog.*;

@androidx.media3.common.util.UnstableApi
public final class Cinema extends Lume {
    private Service api;
    private Playback playback;
    private final Deque<Runnable> history = new ArrayDeque<>();
    private Runnable route;
    private boolean busy;
    private int focusIndex;

    private interface Result<T> { void accept(T data) throws Exception; }

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        registerBackHandler();
        String origin = getSharedPreferences("cinema", MODE_PRIVATE).getString("origin", "");
        if (origin.isEmpty()) { login(); return; }
        api = new Service(this, origin);
        load(api::restore, ok -> { if (ok) home(); else login(); });
    }

    private void registerBackHandler() {
        if (android.os.Build.VERSION.SDK_INT >= 33)
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(0, this::back);
    }
    // Only the pre-33 platform uses this method. Newer versions use registerBackHandler.
    @android.annotation.SuppressLint("GestureBackNavigation")
    @Override public void onBackPressed() { back(); }
    private void back() {
        if (playback != null && playback.dismiss()) return;
        if (history.isEmpty()) { finish(); return; }
        stopPlayback();
        route = history.pop();
        route.run();
    }
    private void go(Runnable next) {
        if (route != null) {
            Runnable prior = route;
            int index = page.getFocusables(View.FOCUS_FORWARD).indexOf(getCurrentFocus());
            history.push(() -> {
                route = prior;
                focusIndex = Math.max(0, index);
                prior.run();
            });
        }
        focusIndex = 0;
        route = next;
        next.run();
    }
    private void start(boolean nav) {
        busy = false;
        canvas();
        if (!nav) return;
        LinearLayout bar = row(page);
        logo(bar);
        button(bar, "Início", this::home);
        button(bar, "Filmes", () -> go(() -> browse("Filmes", "/movies/", 1, false)));
        button(bar, "Explorar", () -> go(() -> explore("")));
        button(bar, "Buscar", () -> go(() -> search(false, "", 0)));
        button(bar, "Astra", () -> go(() -> search(true, "", 90)));
        button(bar, "Minha lista", () -> go(this::saved));
        button(bar, "Matinê", () -> go(this::pair));
        button(bar, "Sair", () -> {
            if (!busy) load(() -> { api.logout(); return true; }, done -> login());
        });
        space(page, 6);
    }
    private void restoreFocus() {
        if (focusIndex <= 0) return;
        List<View> views = page.getFocusables(View.FOCUS_FORWARD);
        if (views.size() > focusIndex) views.get(focusIndex).requestFocus();
        focusIndex = 0;
    }
    private <T> void load(Callable<T> work, Result<T> done) {
        int ticket = generation;
        busy = true;
        worker.execute(() -> {
            try {
                T result = work.call();
                main.post(() -> {
                    if (ticket != generation) return;
                    busy = false;
                    try { done.accept(result); }
                    catch (Exception badData) { failure(badData); }
                });
            } catch (Exception error) {
                main.post(() -> {
                    if (ticket != generation) return;
                    busy = false;
                    failure(error);
                });
            }
        });
    }
    private void failure(Exception error) {
        if (error instanceof Service.Expired) {
            login();
            notice("Sessão expirada. Entre novamente.");
            return;
        }
        String message = error instanceof Service.Failure f
                ? (f.status == 401 ? "Confira o usuário e a senha." : "Resposta do servidor · " + f.status)
                : "Confira sua conexão e o endereço do servidor.";
        notice(message);
        if (route != null) {
            LinearLayout controls = row(page);
            button(controls, "Tentar novamente", route);
            button(controls, "Voltar", this::back);
        }
    }
    private void login() {
        history.clear();
        route = null;
        start(false);
        String address = getSharedPreferences("cinema", MODE_PRIVATE).getString("origin", "");
        FrameLayout cover = poster(page, "", MATCH_PARENT, 494, true);
        LinearLayout box = add(cover, stack(false), MATCH_PARENT, MATCH_PARENT);
        box.setGravity(Gravity.CENTER_VERTICAL);
        box.setPadding(px(32), 0, 0, 0);
        logo(add(box, stack(true), WRAP_CONTENT, WRAP_CONTENT));
        space(box, 18);
        folio(box, "L U M E     /     ANDROID TV");
        text(box, "Sua sessão.", 46, italic, PAPER);
        space(box, 10);
        EditText host = field(box, "Servidor  ·  https://", 344, InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        host.setText(address);
        space(box, 7);
        EditText name = field(box, "Usuário", 344, InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        space(box, 7);
        EditText password = field(box, "Senha", 344, InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        password.setSaveEnabled(false);
        host.setImeOptions(android.view.inputmethod.EditorInfo.IME_ACTION_NEXT);
        name.setImeOptions(android.view.inputmethod.EditorInfo.IME_ACTION_NEXT);
        password.setImeOptions(android.view.inputmethod.EditorInfo.IME_ACTION_DONE);
        space(box, 9);
        Runnable enter = () -> {
            if (busy) return;
            String user = name.getText().toString().trim(), pass = password.getText().toString();
            try { api = new Service(this, host.getText().toString()); }
            catch (IllegalArgumentException bad) { notice("Informe a origem HTTPS da API, sem caminho."); return; }
            if (user.isEmpty() || pass.isEmpty()) { notice("Preencha usuário e senha."); return; }
            password.setText("");
            Service session = api;
            load(() -> { session.login(user, pass); return true; }, ok -> home());
        };
        button(row(box), "Entrar     →", enter);
        password.setOnEditorActionListener((v, id, e) -> { enter.run(); return true; });
        if (!address.isEmpty()) name.requestFocus();
        else host.requestFocus();
    }

    private void home() {
        history.clear();
        route = this::home;
        start(true);
        TextView status = folio(page, "PREPARANDO SUA SESSÃO…");
        load(() -> new JSONObject[]{(JSONObject) api.get("/home/feed/"),
                (JSONObject) api.get("/discovery/libraries/")}, data -> {
            status.setVisibility(View.GONE);
            JSONObject feed = data[0], rails = feed.getJSONObject("rails");
            List<JSONObject> libraries = list(data[1].optJSONArray("libraries"));
            List<JSONObject> choices = new ArrayList<>();
            JSONObject lead = feed.optJSONObject("hero");
            if (lead != null) choices.add(lead);
            for (JSONObject library : libraries) {
                List<JSONObject> items = list(library.optJSONArray("items"));
                if (!items.isEmpty()) choices.add(items.get(0));
            }
            choices.addAll(list(rails.optJSONArray("recommended")));
            choices.addAll(list(rails.optJSONArray("recently_added")));
            LinkedHashMap<String, JSONObject> unique = new LinkedHashMap<>();
            for (JSONObject obj : choices) unique.putIfAbsent(key(obj), obj);
            if (unique.isEmpty()) { heading("O catálogo ainda está vazio."); return; }
            List<JSONObject> films = new ArrayList<>(unique.values());
            FrameLayout stage = add(page, new FrameLayout(this), MATCH_PARENT, 248);
            showFeature(stage, films, 0);
            rail("Continuar assistindo", list(rails.optJSONArray("continue_watching")));
            rail("Para você", films);
            for (JSONObject library : libraries) {
                String name = title(library);
                if ("movies".equals(first(library, "hash"))) continue;
                LinearLayout bar = rail(name, list(library.optJSONArray("items")));
                if (bar != null && !first(library, "hash").isEmpty())
                    button(bar, "Ver tudo", () -> go(() -> browse(name, "/contents/" + key(library) + "/media/all/", 1, true)));
            }
            rail("Chegaram agora", list(rails.optJSONArray("recently_added")));
            for (JSONObject group : list(feed.optJSONArray("extra_rails")))
                rail(title(group), list(group.optJSONArray("items")));
            restoreFocus();
        });
    }

    private void showFeature(FrameLayout stage, List<JSONObject> options, int index) {
        stage.removeAllViews();
        JSONObject item = options.get(index);
        LinearLayout bar = hero(stage, item, "EM CARTAZ     /     0" + (index + 1));
        button(bar, "▶   Ver detalhes", () -> open(item)).requestFocus();
        int count = Math.min(options.size(), 5);
        if (count > 1) button(bar, "Próximo destaque   →", () -> showFeature(stage, options, (index + 1) % count));
    }
    private void open(JSONObject item) { go(() -> detail(item)); }
    private LinearLayout rail(String label, List<JSONObject> items) {
        if (items.isEmpty()) return null;
        heading(label);
        LinearLayout bar = row(page);
        for (JSONObject obj : items) card(bar, obj, () -> open(obj));
        return bar;
    }
    private void browse(String label, String path, int number, boolean series) {
        start(true);
        heading(label);
        load(() -> api.get(path + (path.contains("?") ? "&" : "?") + "page=" + number), data -> {
            List<JSONObject> items = list(data);
            if (items.isEmpty()) text(page, "Nenhum título por aqui.", 16, sans, SOFT);
            LinearLayout line = null;
            for (int i = 0; i < items.size(); i++) {
                if (i % 4 == 0) line = row(page);
                JSONObject item = items.get(i);
                if (series) item.put("type", "media");
                if (path.contains("/seasons/")) item.put("type", "episode");
                card(line, item, () -> open(item));
                if (i == 0) line.getChildAt(0).requestFocus();
            }
            if (more(data)) button(row(page), "Próxima página", () -> go(() -> browse(label, path, number + 1, series)));
            restoreFocus();
        });
    }

    private void search(boolean astra, String q, int minutes) {
        start(true);
        space(page, 12);
        folio(page, astra ? "ASTRA    /    PULSO" : "EM TODA A BIBLIOTECA");
        text(page, astra ? "Quanto tempo você tem?" : "O que vamos assistir?", 39, italic, PAPER);
        LinearLayout controls = row(page);
        EditText input = field(controls, astra ? "Uma comédia que eu nunca vi" : "Filme, série ou pessoa", 350, InputType.TYPE_CLASS_TEXT);
        input.setText(q);
        space(controls, 8);
        Runnable run = () -> {
            String term = input.getText().toString().trim();
            if (astra) go(() -> search(true, term, minutes));
            else if (!term.isEmpty()) go(() -> browse(term, "/search/?q=" + Uri.encode(term), 1, false));
        };
        button(controls, "Buscar", run);
        input.setOnEditorActionListener((v, id, e) -> { run.run(); return true; });
        if (!astra) { input.requestFocus(); return; }
        for (int n : new int[]{30, 60, 90, 120, 0})
            button(controls, n == 0 ? "Livre" : n + " min", () -> {
                String term = input.getText().toString();
                go(() -> search(true, term, n));
            });
        load(() -> (JSONObject) api.get("/discovery/session/?minutes=" + minutes + "&q=" + Uri.encode(q)), data -> {
            if (rail(minutes == 0 ? "Para você" : "Até " + minutes + " minutos", list(data.optJSONArray("items"))) == null)
                heading("Tente outro tempo ou gênero.");
            restoreFocus();
        });
    }
    private void explore(String hash) {
        start(true);
        load(() -> (JSONObject) api.get("/discovery/network/" + (hash.isEmpty() ? "" : "?hash=" + hash)), data -> {
            JSONObject center = data.getJSONObject("center");
            button(hero(center, "EXPLORAR    /    AFINIDADE"), "Ver detalhes", () -> open(center)).requestFocus();
            heading("Explore uma conexão");
            LinearLayout line = row(page);
            for (JSONObject neighbor : list(data.optJSONArray("neighbors")))
                card(line, neighbor, () -> go(() -> explore(key(neighbor))));
            restoreFocus();
        });
    }

    private void saved() {
        start(true);
        LinearLayout actions = row(page);
        button(actions, "Minha lista", () -> go(() -> browse("Minha lista", "/watchlist/", 1, false)));
        button(actions, "Favoritos", () -> go(() -> browse("Favoritos", "/favorites/", 1, false)));
        load(() -> new Object[]{api.get("/watchlist/"), api.get("/favorites/"), api.get("/user/playlists/")}, data -> {
            rail("Minha lista", list(data[0]));
            rail("Favoritos", list(data[1]));
            for (JSONObject group : list(data[2])) {
                List<JSONObject> items = list(group.optJSONArray("movies"));
                for (JSONObject show : list(group.optJSONArray("series"))) items.add(show.put("type", "media"));
                rail(title(group), items);
            }
            restoreFocus();
        });
    }
    private void detail(JSONObject item) {
        start(true);
        String id = key(item);
        if (series(item)) {
            load(() -> api.get("/media/" + id + "/seasons/"), data -> {
                LinearLayout controls = hero(item, "SÉRIE");
                watchlist(item, controls);
                button(controls, "Playlists", () -> go(() -> playlists(item)));
                heading("Temporadas");
                LinearLayout seasons = row(page);
                boolean first = true;
                for (JSONObject season : list(data)) {
                    int number = season.getInt("number");
                    TextView v = button(seasons, "Temporada " + number, () ->
                            go(() -> browse(title(item), "/media/" + id + "/seasons/" + number + "/episodes/", 1, false)));
                    if (first) v.requestFocus();
                    first = false;
                }
                if (first) heading("Sem episódios disponíveis.");
                restoreFocus();
            });
            return;
        }
        load(() -> (JSONObject) api.get("/screening/" + id + "/"), movie -> {
            LinearLayout bar = hero(movie, "SESSÃO DE CINEMA");
            button(bar, resume(movie) > 0 ? "▶   Continuar" : "▶   Assistir",
                    () -> play(Collections.singletonList(movie), false, false)).requestFocus();
            if (resume(movie) > 0) button(bar, "Do início", () -> play(Collections.singletonList(movie), false, true));
            watchlist(movie, bar);
            button(bar, movie.optBoolean("favorite") ? "♥ Favorito" : "♡ Favoritar",
                    () -> vote(movie, "favorite", !movie.optBoolean("favorite")));
            for (int rating : new int[]{1, -1}) {
                boolean on = movie.optInt("rating") == rating;
                button(bar, (on ? "✓ " : "") + (rating == 1 ? "Gostei" : "Não gostei"),
                        () -> vote(movie, "rating", on ? 0 : rating));
            }
            if (!episode(movie)) button(bar, "Playlists", () -> go(() -> playlists(movie)));
            button(bar, "Conexões", () -> go(() -> explore(id)));
            TextView desc = text(page, first(movie, "description"), 15, sans, SOFT);
            desc.setMaxLines(5);
            space(page, 9);
            restoreFocus();
            if (!episode(movie)) {
                int screen = generation;
                Service session = api;
                worker.execute(() -> {
                    try {
                        JSONObject reply = (JSONObject) session.get("/discovery/network/?hash=" + id);
                        main.post(() -> {
                            if (screen == generation) rail("Conexões", list(reply.optJSONArray("neighbors")));
                        });
                    } catch (Exception ignored) { /* Related titles are optional. */ }
                });
            }
        });
    }
    private void watchlist(JSONObject obj, LinearLayout bar) {
        String type = series(obj) ? "media" : episode(obj) ? "episodes" : "movies";
        TextView toggle = button(bar, obj.optBoolean("is_watchlist") ? "✓ Minha lista" : "+ Minha lista", () -> {});
        toggle.setOnClickListener(v -> {
            if (busy) return;
            load(() -> (JSONObject) api.request("/" + type + "/" + key(obj) + "/toggle-watchlist/", new JSONObject()),
                result -> {
                    boolean saved = result.getBoolean("in_watchlist");
                    obj.put("is_watchlist", saved);
                    toggle.setText(saved ? "✓ Minha lista" : "+ Minha lista");
                });
        });
    }
    private void vote(JSONObject item, String field, Object value) {
        if (!busy) load(() -> api.request("/screening/" + key(item) + "/", new JSONObject().put(field, value)),
                result -> { focusIndex = page.getFocusables(View.FOCUS_FORWARD).indexOf(getCurrentFocus()); route.run(); });
    }
    private void playlists(JSONObject item) {
        start(true);
        heading("Playlists    /    " + title(item));
        LinearLayout line = row(page);
        EditText name = field(line, "Nova playlist", 300, InputType.TYPE_CLASS_TEXT);
        space(line, 10);
        button(line, "Criar e adicionar", () -> {
            String text = name.getText().toString().trim();
            if (!busy && !text.isEmpty()) load(() -> (JSONObject) api.request("/user/playlists/",
                    new JSONObject().put("name", text)), created -> link(item, created, false));
        });
        load(() -> api.get("/user/playlists/"), result -> {
            for (JSONObject group : list(result)) {
                boolean saved = list(group.optJSONArray(series(item) ? "series" : "movies")).stream()
                        .anyMatch(obj -> key(obj).equals(key(item)));
                button(row(page), (saved ? "Remover de " : "Adicionar a ") + title(group), () -> link(item, group, saved));
            }
        });
    }
    private void link(JSONObject item, JSONObject group, boolean remove) {
        String type = series(item) ? "media" : "movie";
        String path = "/user/playlists/" + key(group) + "/" + (remove ? "remove-" : "add-") + type + "/";
        if (!busy) load(() -> api.request(path, new JSONObject().put(type + "_hash", key(item))),
                ok -> { notice("Playlist atualizada."); back(); });
    }

    private JSONObject room(String action, String code) throws Exception {
        return (JSONObject) api.request("/cinema/room/", new JSONObject().put("action", action).put("code", code));
    }
    private void pair() {
        start(true);
        heading("Receber da Matinê");
        text(page, "Na web, abra seu ingresso com a mesma conta e digite este código. Ele vale por 10 minutos.", 15, sans, SOFT);
        load(() -> room("tv", ""), reply -> {
            String code = reply.getString("code");
            text(page, code, 62, serif, EMBER);
            button(row(page), "Cancelar", this::back).requestFocus();
            poll(generation, code);
        });
    }
    private void poll(int screen, String code) {
        main.postDelayed(() -> {
            if (screen != generation || isFinishing()) return;
            load(() -> room("poll", code), response -> {
                List<JSONObject> items = list(response.optJSONArray("items"));
                if (items.isEmpty()) { poll(screen, code); return; }
                for (JSONObject obj : items) text(page, title(obj), 23, serif, PAPER);
                button(row(page), "Assistir à sessão", () -> {
                    if (!busy) load(() -> room("accept", code),
                            result -> play(list(result.optJSONArray("items")), true, false));
                }).requestFocus();
            });
        }, 4000);
    }

    private void play(List<JSONObject> items, boolean programme, boolean restart) {
        if (busy || items.isEmpty()) return;
        if (playback == null) {
            Runnable previous = route;
            history.push(programme ? this::home : previous);
        }
        stopPlayback();
        start(false);
        JSONObject item = items.get(0);
        String path = (episode(item) ? "/episodes/" : "/movies/") + key(item) + "/";
        route = () -> { history.pop(); play(items, programme, restart); };
        heading("Abrindo " + title(item) + "…");
        load(() -> (JSONObject) api.get(path), full -> {
            if (!key(item).equals(key(full))) throw new JSONException("hash");
            if (episode(item)) full.put("type", "episode");
            List<JSONObject> pending = new ArrayList<>(items.subList(1, items.size()));
            if (!programme && !next(full).isEmpty()) pending.add(full.getJSONObject("next_episode").put("type", "episode"));
            playback = new Playback(this, api, full, programme, restart,
                    pending.isEmpty() ? null : () -> play(pending, programme, true), this::back);
        });
    }
    private void stopPlayback() {
        if (playback != null) { playback.close(); playback = null; }
    }
    @Override public boolean dispatchKeyEvent(KeyEvent event) {
        if (playback != null && playback.keys(event)) return true;
        return super.dispatchKeyEvent(event);
    }
    @Override protected void onStop() {
        if (playback != null) playback.pause();
        super.onStop();
    }
    @Override protected void onDestroy() {
        stopPlayback();
        super.onDestroy();
    }
}
