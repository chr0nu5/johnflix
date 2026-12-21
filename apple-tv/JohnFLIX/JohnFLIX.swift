import SwiftUI

enum SectionID: String, CaseIterable, Identifiable, Hashable {
    case home = "Hoje"
    case explore = "Explorar"
    case movies = "Filmes"
    case collections = "Mostras"
    case saved = "Minha lista"
    case playlists = "Minhas playlists"
    case libraries = "Bibliotecas"
    case search = "Buscar"
    case astra = "Astra"
    case profile = "Perfil"
    var id: Self { self }
    var icon: String {
        switch self {
        case .home: return "house"
        case .explore: return "safari"
        case .movies: return "movieclapper"
        case .collections: return "rectangle.stack"
        case .saved: return "bookmark"
        case .playlists: return "list.and.film"
        case .libraries: return "square.stack.3d.up"
        case .search: return "magnifyingglass"
        case .astra: return "sun.max"
        case .profile: return "person"
        }
    }
}

enum Route: Hashable {
    case section(SectionID)
    case library(Library)
    case details(Title)
    case neighbors(Title)
    case mood(String)
    case rail(String, String)
}

@MainActor final class Cinema: ObservableObject {
    @Published var api = API(.initial)
    @Published var signedIn: Bool?
    @Published var programme: Programme?
    @Published var failed: String?
    @Published var paths: [Route] = []
    @Published var playback: Title?
    var screening: [Title] = []
    @Published var playlistItem: Title?
    @Published var notice: String?
    @Published var saved: [String: Bool] = [:]
    @Published var previewSound = false
    @Published var previews = true
    @Published var busy = false
    @Published var playingError: String?
    @Published var revision = 0
    var previewAllowed: Bool { previews && playback == nil && playlistItem == nil && !busy }
    private var noticeTask: Task<Void, Never>?

    func restore() async {
        do { signedIn = try await api.restore() } catch {
            signedIn = false
            message(error.localizedDescription)
        }
    }
    func load() async {
        let source = api
        do {
            let value = try await source.programme()
            guard source === api, signedIn == true else { return }
            programme = value
            failed = nil
        } catch {
            if Task.isCancelled { return }
            if case APIError.expired = error {
                await logout()
            } else if programme == nil {
                failed = error.localizedDescription
            } else {
                message(error.localizedDescription)
            }
        }
    }
    func logout() async {
        do {
            try await api.logout()
            paths = []
            programme = nil
            signedIn = false
            failed = nil
            saved = [:]
            previewSound = false
            api = API(api.service)
        } catch { message(error.localizedDescription) }
    }
    func message(_ text: String) {
        noticeTask?.cancel()
        notice = text
        noticeTask = Task {
            try? await Task.sleep(for: .seconds(3))
            if !Task.isCancelled { notice = nil }
        }
    }
    func handle(_ error: Error) {
        guard !Task.isCancelled else { return }
        if case APIError.expired = error { Task { await logout() } }
        message(error.localizedDescription)
    }
    @Published var homeID = UUID()
    func go(_ section: SectionID) {
        if section == .home { homeID = UUID() }
        paths = section == .home ? [] : [.section(section)]
    }
    func open(_ item: Title) { paths.append(.details(item)) }
    func toggle(_ item: Title) async {
        do {
            let result: Saved = try await api.get(
                "/\(item.endpoint)/\(item.hash)/toggle-watchlist/", body: ["hidden": false])
            saved[item.hash] = result.inWatchlist
            revision += 1
            message(result.inWatchlist ? "Salvo em Minha lista" : "Removido de Minha lista")
        } catch { handle(error) }
    }
    func surprise() async {
        do {
            let value: Surprise = try await api.get("/discovery/surprise/")
            if let pick = value.pick { open(pick) } else { go(.explore) }
        } catch { handle(error) }
    }
    func play(_ item: Title) async {
        guard !busy, playback == nil else { return }
        if item.isSeries && item.previewEpisode == nil {
            if paths.last != .details(item) {
                open(item)
            } else {
                message("Escolha um episódio para assistir.")
            }
            return
        }
        busy = true
        defer { busy = false }
        let screen = paths
        let episode = item.isEpisode || item.isSeries
        let hash = item.previewEpisode?.hash ?? item.hash
        do {
            let playable = try await api.playable(hash, episode: episode)
            guard paths == screen, signedIn == true else { return }
            screening = []
            playback = playable
        } catch { handle(error) }
    }
}

@main struct JohnFLIXApp: App {
    @StateObject private var cinema = Cinema()
    init() { Lume.registerFonts() }
    var body: some Scene {
        WindowGroup {
            ZStack {
                Color.ink.ignoresSafeArea()
                if let signedIn = cinema.signedIn {
                    if signedIn {
                        if cinema.programme != nil {
                            Theatre()
                        } else if let message = cinema.failed {
                            VStack {
                                Retry(message: message) { cinema.failed = nil }.frame(height: 400)
                                Pill(text: "Voltar ao login") { Task { await cinema.logout() } }
                            }
                        } else {
                            ProgressView().task { await cinema.load() }
                        }
                    } else {
                        Login()
                    }
                } else {
                    Logo(size: 56).task { await cinema.restore() }
                }
                if cinema.busy { ProgressView().padding(32).background(.black.opacity(0.7), in: Circle()) }
                if let text = cinema.notice {
                    Text(text).font(.manrope(23)).padding(.horizontal, 36).padding(.vertical, 18)
                        .foregroundStyle(Color.ink).background(Color.paper, in: Capsule())
                        .frame(maxHeight: .infinity, alignment: .bottom).padding(.bottom, 80)
                        .allowsHitTesting(false)
                }
            }
            .fullScreenCover(
                item: $cinema.playback,
                onDismiss: {
                    Task {
                        await cinema.load()
                        cinema.revision += 1
                    }
                }
            ) { item in
                PlayerScreen(item: item, api: cinema.api, programme: cinema.screening)
            }
            .fullScreenCover(item: $cinema.playlistItem) { item in
                PlaylistPicker(item: item).environmentObject(cinema)
            }
            .font(.manrope(23)).foregroundStyle(Color.paper)
            .preferredColorScheme(.dark)
            .environmentObject(cinema)
        }
    }
}

struct Retry: View {
    let message: String
    let action: () -> Void
    var body: some View {
        VStack(spacing: 32) {
            Logo(size: 40)
            Text(message).foregroundStyle(Color.ash).frame(maxWidth: 920).multilineTextAlignment(.center)
            Pill(text: "Tentar novamente", symbol: "arrow.clockwise", active: true, action: action)
        }.frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

struct Login: View {
    @EnvironmentObject private var cinema: Cinema
    @State private var host = Service.initial.rawValue
    @State private var user = ""
    @State private var password = ""
    @State private var pending = false
    var body: some View {
        HStack(spacing: 0) {
            VStack(alignment: .leading, spacing: 34) {
                Logo(size: 44)
                Display("A sessão é sua.", size: 100).padding(.vertical, 22)
                TextField("https://api.example.org", text: $host).autocorrectionDisabled()
                    .onChange(of: host) { _, _ in password = "" }.disabled(pending)
                Folio("Usuário ou e-mail")
                TextField("Usuário", text: $user).textContentType(.username).autocorrectionDisabled()
                Folio("Senha")
                SecureField("Senha", text: $password).textContentType(.password)
                Pill(text: pending ? "Entrando…" : "Entrar", symbol: "arrow.right", active: true) {
                    Task {
                        pending = true
                        defer { pending = false }
                        do {
                            guard let server = Service.verified(host) else { throw APIError.invalid }
                            cinema.api = API(server)
                            try await cinema.api.login(
                                username: user.trimmingCharacters(in: .whitespacesAndNewlines),
                                password: password)
                            password = ""
                            UserDefaults.standard.set(server.rawValue, forKey: "service")
                            cinema.signedIn = true
                        } catch { cinema.handle(error) }
                    }
                }.disabled(pending || user.isEmpty || password.isEmpty || Service.verified(host) == nil)

            }.frame(width: 654).padding(.horizontal, 86)
            Artwork(nil).overlay(alignment: .leading) {
                Iris(size: 720).offset(x: -360).opacity(0.85)
            }.clipShape(RoundedRectangle(cornerRadius: 12)).padding(26)
        }.ignoresSafeArea()
    }
}

struct Theatre: View {
    @EnvironmentObject private var cinema: Cinema
    @State private var menu = false
    private var selected: SectionID {
        if case .section(let section) = cinema.paths.first { return section }
        if case .library = cinema.paths.first { return .libraries }
        return .home
    }
    var body: some View {
        HStack(spacing: 0) {
            Spine(current: selected) { menu = true }.zIndex(2)
            NavigationStack(path: $cinema.paths) {
                if let programme = cinema.programme {
                    Home(programme: programme).id(cinema.homeID)
                        .navigationDestination(for: Route.self) { route in
                            destination(route).background(Color.ink.ignoresSafeArea())
                        }
                }
            }
            .frame(width: 1920 - Lume.spine, height: 1080)
            .clipped()
        }
        .frame(width: 1920, height: 1080)
        .ignoresSafeArea()
        .task {
            while !Task.isCancelled {
                do { try await Task.sleep(for: .seconds(300)) } catch { return }
                if cinema.paths.isEmpty && cinema.playback == nil { await cinema.load() }
            }
        }
        .fullScreenCover(isPresented: $menu) {
            IndexSheet { section in
                menu = false
                cinema.go(section)
            }
        }

    }
    @ViewBuilder private func destination(_ route: Route) -> some View {
        switch route {
        case .details(let item): Screening(item: item)
        case .library(let library): Catalogue(library: library)
        case .neighbors(let item): Constellation(seed: item)
        case .mood(let mood): Astra(initialMood: mood)
        case .rail(let key, let name):
            ScrollView {
                LazyVStack(spacing: 38) {
                    Mast()
                    Display(name).frame(width: Lume.width, alignment: .leading)
                    Results(path: "/browse/\(key)/")
                }.padding(.bottom, 70)
            }.ignoresSafeArea()
        case .section(let section):
            switch section {
            case .movies: Catalogue()
            case .explore: Constellation()
            case .astra: Astra()
            case .search: Search()
            case .saved: SavedList()
            case .profile: Profile()
            default: Shelves(section: section)
            }
        }
    }
}

struct Spine: View {
    let current: SectionID
    let menu: () -> Void
    @EnvironmentObject private var cinema: Cinema
    @FocusState private var focus: SectionID?
    var body: some View {
        VStack(spacing: 0) {
            Button(action: menu) {
                VStack(spacing: 7) {
                    ForEach(0..<2, id: \.self) { _ in Capsule().frame(width: 29, height: 2) }
                }
                .frame(width: 54, height: 54)
            }.buttonStyle(LumeButton(radius: 27)).accessibilityLabel("Menu").padding(.top, 26)
            Spacer()
            VStack(spacing: 12) {
                ForEach(SectionID.allCases.prefix(6)) { tab in link(tab) }
            }
            Spacer()
            link(.profile).padding(.bottom, 36)
        }
        .frame(width: Lume.spine, height: 1080)
        .background(Color.ink)
        .overlay(alignment: .trailing) { Rectangle().fill(Color.rule).frame(width: 1) }
        .focusSection()
    }
    func link(_ tab: SectionID) -> some View {
        Button {
            cinema.go(tab)
        } label: {
            Image(systemName: tab.icon)
                .font(.system(size: 27, weight: .regular))
                .frame(width: 56, height: 56)
                .foregroundStyle(current == tab || focus == tab ? Color.fire : .ash)
                .background(tab == .profile ? Color(0x242321) : .clear, in: Circle())
                .overlay(alignment: .leading) {
                    if current == tab {
                        Capsule().fill(Color.fire).frame(width: 4, height: 36).offset(x: -20)
                    }
                }
        }
        .buttonStyle(LumeButton(radius: 28))
        .focused($focus, equals: tab)
        .accessibilityLabel(tab.rawValue)
        .overlay(alignment: .leading) {
            if focus == tab {
                Text(tab.rawValue).font(.manrope(22, 700)).fixedSize()
                    .foregroundStyle(Color.ink).padding(.horizontal, 20).padding(.vertical, 12)
                    .background(Color.paper, in: RoundedRectangle(cornerRadius: 7)).offset(x: 78)
                    .allowsHitTesting(false)
            }
        }
    }
}
struct Mast: View {
    @EnvironmentObject private var cinema: Cinema
    var body: some View {
        HStack(spacing: 46) {
            Button {
                cinema.go(.home)
            } label: {
                Logo().padding(6)
            }
            .buttonStyle(LumeButton()).padding(.trailing, 28)
            ForEach([SectionID.movies, .libraries, .collections]) { section in
                Button {
                    cinema.go(section)
                } label: {
                    Text(section.rawValue).padding(8)
                }
                .buttonStyle(LumeButton())
            }
            Spacer()
            Button {
                cinema.go(.search)
            } label: {
                Label("Buscar", systemImage: "magnifyingglass").padding(8)
            }.buttonStyle(LumeButton())
            Rectangle().fill(Color.rule).frame(width: 1, height: 31)
            Button {
                cinema.go(.astra)
            } label: {
                HStack(spacing: 12) {
                    Iris(size: 34)
                    Text("Astra")
                }.padding(8)
            }.buttonStyle(LumeButton())
        }
        .font(.manrope(21)).frame(width: Lume.width, height: 108).focusSection()
    }
}

struct IndexSheet: View {
    @Environment(\.dismiss) private var dismiss
    let go: (SectionID) -> Void
    var body: some View {
        HStack {
            VStack(alignment: .leading, spacing: 20) {
                Logo(size: 40).padding(.bottom, 30)
                ForEach(Array(SectionID.allCases.enumerated()), id: \.offset) { i, section in
                    Button {
                        go(section)
                    } label: {
                        HStack(spacing: 24) {
                            Folio(String(format: "%02d", i + 1)).foregroundStyle(Color.fire)
                            Text(section.rawValue).font(.manrope(29, 600))
                            Spacer()
                            Image(systemName: "arrow.up.right")
                        }.padding(.horizontal, 18).frame(width: 510, height: 60)
                    }.buttonStyle(LumeButton())
                }
            }.padding(.horizontal, 70).frame(maxHeight: .infinity).background(Color(0x171614))
            Spacer()
        }.foregroundStyle(Color.paper).background(Color.ink).ignoresSafeArea().onExitCommand { dismiss() }
    }
}
