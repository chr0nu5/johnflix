import SwiftUI

struct Catalogue: View {
    var library: Library?
    @EnvironmentObject private var cinema: Cinema
    @State private var picks: [Title] = []
    @State private var order = "-created_date"
    @State private var resumeItems: [Title] = []
    var body: some View {
        let name = library?.name.translated ?? "Filmes"
        let path = library.map { "/contents/\($0.id)/media/all/" } ?? "/movies/"
        ScrollView {
            LazyVStack(spacing: 42) {
                VStack(spacing: 0) {
                    Mast()
                    if !picks.isEmpty { Marquee(items: picks, label: name) }
                }
                HStack(spacing: 24) {
                    Display(name, size: 71)
                    Spacer()
                    Pill(text: "Recentes", active: order == "-created_date") { order = "-created_date" }
                    Pill(text: "Título A–Z", active: order == "title") { order = "title" }
                    if library == nil {
                        Pill(text: "Mais vistos", active: order == "-views") { order = "-views" }
                    }
                    Pill(text: "Buscar", symbol: "magnifyingglass") { cinema.go(.search) }
                }.frame(width: Lume.width).focusSection()
                if !resumeItems.isEmpty { Rail(name: "Continue assistindo", items: resumeItems) }
                Results(path: path, query: ["ordering": order])
            }.padding(.bottom, 70)
        }
        .scrollIndicators(.hidden).ignoresSafeArea()
        .task {
            do {
                if let library {
                    let data: Libraries = try await cinema.api.get(
                        "/discovery/libraries/", ["library": library.id])
                    picks = data.libraries.first?.items ?? library.items
                } else {
                    let page: Page<Title> = try await cinema.api.get(
                        "/movies/", ["ordering": "-views", "page_size": "14"])
                    picks = page.results.filter { $0.image != nil }
                }
                picks = Array(picks.unique.prefix(5))
                if let library {
                    let list: Page<Title>? = try? await cinema.api.get(
                        "/contents/\(library.id)/media/continue-watching/")
                    resumeItems = list?.results ?? []
                }
            } catch { cinema.handle(error) }
        }
    }
}

struct Results: View {
    let path: String
    var query: [String: String] = [:]
    var revision: Int = 0
    @EnvironmentObject private var cinema: Cinema
    @State private var items: [Title] = []
    @State private var more = false
    @State private var loading = true
    @State private var errorText: String?
    @State private var page = 1
    private var key: String {
        path + query.sorted { $0.key < $1.key }.map { "\($0.key)=\($0.value)" }.joined(separator: "&")
            + "#\(revision)"
    }
    var body: some View {
        VStack(spacing: 32) {
            GridOfTitles(items: items)
            if loading {
                ProgressView()
            } else if let errorText {
                Retry(message: errorText) { Task { await fetch(page) } }
            } else if more {
                Pill(text: "Carregar mais", symbol: "plus") { Task { await fetch(page + 1) } }
            } else if items.isEmpty {
                Text("Nada por aqui ainda").foregroundStyle(Color.ash)
            }
        }
        .frame(width: Lume.width)
        .task(id: key) {
            items = []
            more = false
            page = 1
            await fetch(1)
        }
    }
    private func fetch(_ index: Int) async {
        loading = true
        errorText = nil
        page = index
        do {
            var params = query
            params["page"] = String(index)
            let batch: Page<Title> = try await cinema.api.get(path, params)
            try Task.checkCancellation()
            items = (items + batch.results).unique
            more = batch.hasMore
        } catch {
            if Task.isCancelled { return }
            errorText = error.localizedDescription
            if case APIError.expired = error { cinema.handle(error) }
        }
        loading = false
    }
}
struct GridOfTitles: View {
    let items: [Title]
    var body: some View {
        LazyVGrid(
            columns: Array(repeating: GridItem(.fixed(404), spacing: 22), count: 4), alignment: .leading,
            spacing: 39
        ) {
            ForEach(items.unique) { item in Tile(item: item, width: 404) }
        }.frame(width: Lume.width)
    }
}

struct SavedList: View {
    @EnvironmentObject private var cinema: Cinema
    @State private var filter = ""
    var body: some View {
        ScrollView {
            LazyVStack(spacing: 44) {
                Mast()
                HStack(spacing: 21) {
                    Display("Minha lista")
                    Spacer()
                    ForEach(["", "movie", "media", "episode", "favorites"], id: \.self) { key in
                        Pill(
                            text: [
                                "": "Tudo", "movie": "Filmes", "media": "Séries", "episode": "Episódios",
                                "favorites": "Favoritos",
                            ][key] ?? "", active: filter == key
                        ) {
                            filter = key
                        }
                    }
                }.frame(width: Lume.width)
                Results(
                    path: filter == "favorites" ? "/favorites/" : "/watchlist/",
                    query: filter == "favorites" || filter.isEmpty ? [:] : ["type": filter],
                    revision: cinema.revision)
            }.padding(.bottom, 70)
        }.ignoresSafeArea()
    }
}
struct Search: View {
    @State private var text = ""
    @State private var term = ""
    @FocusState private var typing: Bool
    var body: some View {
        ScrollView {
            LazyVStack(spacing: 45) {
                Mast()
                HStack(spacing: 58) {
                    Display("Buscar")
                    TextField("Título, gênero, pessoa…", text: $text).autocorrectionDisabled().focused(
                        $typing)
                }.frame(width: Lume.width)
                if term.isEmpty { Moods() } else { Results(path: "/search/", query: ["q": term]) }
            }.padding(.bottom, 70)
        }
        .ignoresSafeArea().onAppear { typing = true }
        .task(id: text) {
            do {
                try await Task.sleep(for: .milliseconds(300))
                term = text.trimmingCharacters(in: .whitespacesAndNewlines)
            } catch {}
        }
    }
}
struct Shelves: View {
    let section: SectionID
    @EnvironmentObject private var cinema: Cinema
    @State private var groups: [Group] = []
    @State private var lists: [Playlist] = []
    @State private var loaded = false
    @State private var errorText = ""
    var body: some View {
        ScrollView {
            LazyVStack(alignment: .center, spacing: 36) {
                Mast()
                Display(section.rawValue).frame(width: Lume.width, alignment: .leading)
                if section == .libraries, let programme = cinema.programme {
                    Portals(programme: programme, large: true)
                    ForEach(programme.channels) { lib in Rail(name: lib.name.translated, items: lib.items) }
                } else if !errorText.isEmpty {
                    Retry(message: errorText) { Task { await load() } }
                } else if !loaded {
                    ProgressView()
                } else if section == .collections {
                    ForEach(groups) { group in Rail(name: group.title.translated, items: group.items) }
                } else {
                    if lists.isEmpty {
                        Text("Abra a ficha de um título para criar sua primeira playlist.").foregroundStyle(
                            Color.ash)
                        Pill(text: "Ver filmes", active: true) { cinema.go(.movies) }
                    }
                    ForEach(lists) { list in Rail(name: list.name, items: list.items) }
                }
            }.padding(.bottom, 72)
        }.ignoresSafeArea().task(id: cinema.revision) { await load() }
    }
    private func load() async {
        errorText = ""
        do {
            if section == .collections {
                let data: Page<Group> = try await cinema.api.get("/discovery/collections/")
                groups = data.results
            } else if section == .playlists {
                lists = try await cinema.api.get("/user/playlists/")
            }
            loaded = true
        } catch { if !Task.isCancelled { errorText = error.localizedDescription } }
    }
}

struct Profile: View {
    @EnvironmentObject private var cinema: Cinema
    var body: some View {
        VStack(alignment: .leading, spacing: 44) {
            Logo(size: 39)
            Display("Perfil")
            Pill(
                text: cinema.previews ? "Prévias ativadas" : "Prévias pausadas", symbol: "film",
                active: cinema.previews
            ) { cinema.previews.toggle() }
            Pill(text: cinema.previewSound ? "Prévias com som" : "Prévias sem som", symbol: "speaker") {
                cinema.previewSound.toggle()
            }
            Receiver()
            Folio(cinema.api.service.rawValue)
            Pill(text: "Sair", symbol: "rectangle.portrait.and.arrow.right") {
                Task { await cinema.logout() }
            }
        }.frame(width: Lume.width, alignment: .leading)
    }
}

struct Astra: View {
    @EnvironmentObject private var cinema: Cinema
    @State private var mood: String
    @State private var minutes = 90
    @State private var episodes = false
    @State private var unseen = false
    @State private var text = ""
    @State private var picks: [Title] = []
    @State private var loading = true
    init(initialMood: String = "") {
        _mood = State(initialValue: initialMood)
    }
    var body: some View {
        ScrollView {
            LazyVStack(spacing: 40) {
                Mast()
                HStack {
                    VStack(alignment: .leading, spacing: 20) {
                        Edition(label: "Astra")
                        Display("Escolha por tempo", size: 88)
                    }
                    Spacer()
                    TextField("Uma comédia de 90 min que nunca vi", text: $text).frame(width: 790)
                }
                HStack(spacing: 18) {
                    Pill(text: "Filmes", active: !episodes) { episodes = false }
                    Pill(text: "Episódios", active: episodes) { episodes = true }
                    Divider().frame(height: 40)
                    ForEach([30, 60, 90, 120, 0], id: \.self) { value in
                        Pill(text: value == 0 ? "Sem limite" : "\(value) min", active: minutes == value) {
                            minutes = value
                        }
                    }
                    Pill(text: "Nunca vi", active: unseen) { unseen.toggle() }
                    Spacer()
                }.focusSection()
                HStack(spacing: 18) {
                    ForEach(Moods.values, id: \.0) { key, label in
                        Pill(text: label, active: mood == key) { mood = key == mood ? "" : key }
                    }
                    Spacer()
                }.focusSection()
                if loading {
                    ProgressView()
                } else if picks.isEmpty {
                    Text("Tente outro tempo ou estilo.").foregroundStyle(Color.ash)
                } else {
                    GridOfTitles(items: picks)
                }
            }.frame(width: Lume.width).padding(.bottom, 72)
        }.ignoresSafeArea()
            .task(id: "\(mood)-\(minutes)-\(episodes)-\(unseen)-\(text)") {
                loading = true
                do {
                    try await Task.sleep(for: .milliseconds(250))
                    let value: SessionPicks = try await cinema.api.get(
                        "/discovery/session/",
                        [
                            "mood": mood, "minutes": String(minutes), "kind": episodes ? "episode" : "movie",
                            "unseen": String(unseen), "q": text,
                        ])
                    try Task.checkCancellation()
                    picks = value.items
                } catch {
                    if Task.isCancelled { return }
                    cinema.handle(error)
                }
                loading = false
            }
    }
}

private struct Receiver: View {
    private struct Pick: Decodable {
        let hash: String
        let type: String
        let title: String
    }
    private struct Reply: Decodable {
        let code: String?
        let items: [Pick]
    }
    @EnvironmentObject private var cinema: Cinema
    @State private var code = ""
    @State private var pending = false
    @State private var prompt = ""
    @State private var pairing = false

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Pill(text: code.isEmpty ? "Receber da Matinê" : "Cancelar  ·  " + code, symbol: "tv") {
                if !code.isEmpty { code = ""; prompt = ""; return }
                pending = true
                Task {
                    defer { pending = false }
                    do {
                        let response: Reply = try await cinema.api.get("/cinema/room/", body: ["action": "tv"])
                        code = response.code ?? ""
                    } catch { cinema.handle(error) }
                }
            }.disabled(pending)
            if !code.isEmpty {
                Folio("Matinê na web  /  Apple TV  /  mesma conta  ·  10 min")
            }
        }
        .task(id: code) {
            let token = code
            guard !token.isEmpty else { return }
            do {
                while !Task.isCancelled {
                    try await Task.sleep(for: .seconds(4))
                    let response: Reply = try await cinema.api.get("/cinema/room/", body: ["action": "poll", "code": token])
                    guard !Task.isCancelled, code == token else { return }
                    if !response.items.isEmpty {
                        prompt = response.items.map(\.title).joined(separator: "  +  ")
                        pairing = true
                        return
                    }
                }
            } catch {
                if !Task.isCancelled { code = ""; cinema.message("Código expirado ou conexão indisponível.") }
            }
        }
        .alert("Assistir agora?", isPresented: $pairing) {
            Button("Cancelar", role: .cancel) { code = "" }
            Button("Assistir") {
                let token = code
                code = ""
                let api = cinema.api
                pending = true
                Task {
                    defer { pending = false }
                    do {
                        let response: Reply = try await api.get("/cinema/room/", body: ["action": "accept", "code": token])
                        var titles = [Title]()
                        for pick in response.items { titles.append(try await api.playable(pick.hash, episode: pick.type == "episode")) }
                        guard cinema.api === api, cinema.signedIn == true, cinema.playback == nil,
                              let title = titles.first else { return }
                        cinema.screening = titles
                        cinema.playback = title
                    } catch { cinema.handle(error) }
                }
            }
        } message: { Text(prompt) }
    }
}
