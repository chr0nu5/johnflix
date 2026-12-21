import SwiftUI

struct Screening: View {
    let item: Title
    @EnvironmentObject private var cinema: Cinema
    @State private var detail: Title?
    @State private var related: [Title] = []
    @State private var seasons: [Season] = []
    @State private var season: Int?
    @State private var episodes: [Title] = []
    @State private var favorite = false
    @State private var rating = 0
    @State private var voting = false
    @State private var active = false
    @Namespace private var controls
    private var title: Title { detail ?? item }
    private var playable: Title { item.isSeries ? episodes.first ?? item : title }
    var body: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 42) {
                ZStack(alignment: .bottomLeading) {
                    ZStack {
                        Artwork(title.image ?? item.image, pixels: 1920)
                        if active, cinema.previewAllowed, let video = playable.clip {
                            Preview(source: video, audible: cinema.previewSound, delay: 1.5)
                        }
                    }
                    .frame(width: 1824, height: 794)
                    .overlay(
                        LinearGradient(
                            colors: [.ink, .ink.opacity(0.62), .clear], startPoint: .leading,
                            endPoint: .trailing)
                    )
                    .overlay(LinearGradient(colors: [.ink, .clear], startPoint: .bottom, endPoint: .center))
                    VStack(alignment: .leading, spacing: 22) {
                        Edition(
                            label: item.library ?? title.series
                                ?? (item.isSeries ? "Série" : item.isEpisode ? "Episódio" : "Em cartaz"))
                        CoverTitle(
                            title: title.display, size: title.display.count > 26 ? 78 : 109, width: 1000)
                        Meta(item: title)
                        Text(title.description?.nonempty ?? title.text)
                            .font(.manrope(23, 500)).lineSpacing(5).lineLimit(4).foregroundStyle(
                                Color(0xd1ceca)
                            )
                            .frame(width: 800, alignment: .leading)
                        actions.padding(.top, 18)
                    }.frame(width: 1110, alignment: .leading).padding(.leading, Lume.margin).padding(
                        .bottom, 56)
                }
                .overlay(alignment: .topLeading) { Logo().padding(.leading, Lume.margin).padding(.top, 45) }
                .overlay(alignment: .topTrailing) {
                    PreviewButtons().padding(.trailing, Lume.margin).padding(.top, 44)
                }
                .focusScope(controls)
                if item.isSeries {
                    ScrollView(.horizontal) {
                        HStack(spacing: 18) {
                            ForEach(seasons) { s in
                                Pill(
                                    text: s.name?.nonempty ?? "Temporada \(s.number)",
                                    active: season == s.number
                                ) { season = s.number }
                            }
                        }.padding(.horizontal, Lume.margin)
                    }.scrollClipDisabled().focusSection()
                    Rail(name: "Episódios", items: episodes)
                }
                if !related.isEmpty { Rail(name: "Na mesma órbita", items: related) }
            }
            .padding(.bottom, 65)
        }
        .scrollIndicators(.hidden).background(Color.ink).ignoresSafeArea()
        .onAppear { active = true }.onDisappear { active = false }
        .task(id: cinema.revision) { await load() }
        .task(id: season) {
            guard let season else { return }
            do {
                episodes = []
                let response: Page<Title> = try await cinema.api.get(
                    "/media/\(item.id)/seasons/\(season)/episodes/")
                try Task.checkCancellation()
                episodes = response.results.map { $0.asEpisode() }
            } catch { cinema.handle(error) }
        }
    }

    private var actions: some View {
        HStack(spacing: 18) {
            let resume = playable.elapsed > 0 && playable.elapsed < (playable.duration ?? 0) * 0.95
            Pill(text: resume ? "Continuar" : "Assistir", symbol: "play.fill", active: true) {
                Task { await cinema.play(playable) }
            }.prefersDefaultFocus(true, in: controls)
                .onPlayPauseCommand { Task { await cinema.play(playable) } }
            SaveButton(item: title)
            if !item.isSeries {
                CircleButton(symbol: favorite ? "heart.fill" : "heart", label: "Favorito", filled: favorite) {
                    vote(["favorite": !favorite])
                }
                CircleButton(
                    symbol: rating == 1 ? "hand.thumbsup.fill" : "hand.thumbsup", label: "Gostei",
                    filled: rating == 1
                ) { vote(["rating": rating == 1 ? 0 : 1]) }
                CircleButton(
                    symbol: rating == -1 ? "hand.thumbsdown.fill" : "hand.thumbsdown", label: "Não gostei",
                    filled: rating == -1
                ) { vote(["rating": rating == -1 ? 0 : -1]) }
            }
            if !item.isEpisode {
                CircleButton(symbol: "text.badge.plus", label: "Playlist") { cinema.playlistItem = item }
            }
            CircleButton(symbol: "point.3.connected.trianglepath.dotted", label: "Explorar conexões") {
                cinema.paths.append(.neighbors(item))
            }
        }.focusSection()
    }
    private func load() async {
        do {
            if item.isSeries {
                let list: Page<Season> = try await cinema.api.get("/media/\(item.id)/seasons/")
                seasons = list.results.filter { $0.hidden != true }
                if season == nil { season = seasons.first?.number }
            } else {
                let result: Title = try await cinema.api.get("/screening/\(item.id)/")
                detail = result
                favorite = result.favorite ?? false
                rating = result.rating ?? 0
            }
            let network: Network = try await cinema.api.get("/discovery/network/", ["hash": item.id])
            related = network.neighbors
        } catch { cinema.handle(error) }
    }
    private func vote(_ change: [String: Any]) {
        guard !voting else { return }
        voting = true
        Task {
            defer { voting = false }
            do {
                let response: Preference = try await cinema.api.get("/screening/\(item.id)/", body: change)
                favorite = response.favorite
                rating = response.rating
                cinema.revision += 1
            } catch { cinema.handle(error) }
        }
    }
}

struct PlaylistPicker: View {
    let item: Title
    @EnvironmentObject private var cinema: Cinema
    @Environment(\.dismiss) private var dismiss
    @State private var lists: [Playlist] = []
    @State private var name = ""
    @State private var saving = false
    @State private var errorText = ""
    var body: some View {
        HStack(spacing: 0) {
            Artwork(item.image, pixels: 1200)
                .overlay(LinearGradient(colors: [.clear, .ink], startPoint: .center, endPoint: .trailing))
                .overlay(alignment: .bottomLeading) { Display(item.display, size: 84).padding(70) }
            ScrollView {
                VStack(alignment: .leading, spacing: 26) {
                    Display("Minhas playlists", size: 68)
                    if !errorText.isEmpty { Text(errorText).foregroundStyle(Color.ember) }
                    ForEach(lists) { playlist in
                        let included = playlist.items.contains(item)
                        Pill(text: playlist.name, symbol: included ? "checkmark" : "plus", active: included) {
                            save(playlist, remove: included)
                        }
                    }
                    Folio("Nova playlist").padding(.top, 22)
                    TextField("Nome", text: $name)
                    HStack(spacing: 24) {
                        Pill(text: "Criar e adicionar", active: true) { save(nil, remove: false) }
                            .disabled(name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || saving)
                        Pill(text: "Fechar") { dismiss() }
                    }
                }.padding(52)
            }.frame(width: 805)
        }
        .foregroundStyle(Color.paper).background(Color.ink).ignoresSafeArea().onExitCommand { dismiss() }
        .task {
            do { lists = try await cinema.api.get("/user/playlists/") } catch {
                errorText = error.localizedDescription
            }
        }
    }
    private func save(_ list: Playlist?, remove: Bool) {
        guard !saving else { return }
        saving = true
        Task {
            defer { saving = false }
            do {
                let target: Playlist
                if let list {
                    target = list
                } else {
                    target = try await cinema.api.get("/user/playlists/", body: ["name": name])
                    lists.append(target)
                    name = ""
                }
                let kind = item.isSeries ? "media" : "movie"
                let action = remove ? "remove" : "add"
                try await cinema.api.post(
                    "/user/playlists/\(target.id)/\(action)-\(kind)/", [kind + "_hash": item.id])
                cinema.revision += 1
                dismiss()
                cinema.message(remove ? "Removido de \(target.name)" : "Adicionado a \(target.name)")
            } catch { errorText = error.localizedDescription }
        }
    }
}
