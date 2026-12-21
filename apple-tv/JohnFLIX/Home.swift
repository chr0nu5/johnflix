import SwiftUI

struct Home: View {
    let programme: Programme
    @EnvironmentObject private var cinema: Cinema
    var body: some View {
        ScrollView {
            LazyVStack(spacing: 0) {
                Mast()
                Marquee(items: programme.premiere).padding(.bottom, 52)
                Tickets(items: programme.feed.rails.continueWatching).padding(.bottom, 82)
                Portals(programme: programme).padding(.bottom, 70)
                Rail(name: "Entre mundos", items: programme.mix, spotlight: true, more: .section(.libraries))
                Rail(
                    name: "Adicionados recentemente", items: programme.feed.rails.recentlyAdded,
                    spotlight: true, more: .section(.movies))
                Moods()
                Rail(name: "Recomendados para você", items: programme.feed.rails.recommended)
                ForEach(programme.channels) { library in
                    Rail(name: library.name.translated, items: library.items, more: .library(library))
                }
                ForEach(programme.feed.extraRails ?? []) { group in
                    let label = group.title.translated
                    if group.id.hasPrefix("collection:") {
                        Billboard(id: group.id, name: label, items: group.items, total: group.total)
                    } else {
                        Rail(
                            name: label, items: group.items,
                            spotlight: ["hidden_gems", "genre_roulette"].contains(group.id),
                            more: .rail(group.id, label))
                    }
                }
                ForEach(programme.feed.rails.playlists ?? []) { list in
                    Billboard(id: "collection:pl-\(list.hash)", name: list.name, items: list.items)
                }
                if let coverage = programme.feed.coverage?.overall {
                    Button {
                        cinema.go(.explore)
                    } label: {
                        HStack(spacing: 30) {
                            Iris(size: 62)
                            VStack(alignment: .leading, spacing: 7) {
                                Text("Sua exploração").font(.manrope(28, 700))
                                Text("\(coverage.seen) de \(coverage.total) títulos explorados")
                                    .foregroundStyle(Color.ash)
                            }
                            Spacer()
                            Image(systemName: "arrow.up.right")
                        }.padding(32).frame(width: Lume.width).background(
                            Color(0x1C1C1B), in: RoundedRectangle(cornerRadius: 10))
                    }.buttonStyle(LumeButton(lift: 1.01))
                }
            }
            .padding(.bottom, 72)
        }.scrollIndicators(.hidden).background(Color.ink).ignoresSafeArea()
    }
}

struct Marquee: View {
    let items: [Title]
    var label: String?
    @EnvironmentObject private var cinema: Cinema
    @Environment(\.accessibilityReduceMotion) private var reduce
    @State private var selected = 0
    @FocusState private var negative: Int?
    @FocusState private var play: Bool
    @State private var visible = false
    @State private var initialFocus = true
    @State private var onScreen = false
    @Namespace private var hero
    private let height: CGFloat = 626
    var body: some View {
        if let item = items[safe: selected] ?? items.first {
            ZStack(alignment: .leading) {
                photo(item)
                    .frame(maxWidth: .infinity, alignment: .trailing)
                VStack(alignment: .leading, spacing: 0) {
                    Edition(label: label ?? item.library ?? "Em cartaz")
                    VStack(alignment: .leading, spacing: 0) {
                        CoverTitle(title: item.display, size: titleSize(item.display.count), width: 920)
                            .frame(width: 925, alignment: .leading)
                            .padding(.top, 18).padding(.bottom, 20)
                        Meta(item: item)
                        if !item.text.isEmpty {
                            Text(item.text).font(.manrope(22, 500)).foregroundStyle(Color(0xd1ceca))
                                .lineLimit(2).lineSpacing(5).frame(width: 670, alignment: .leading).padding(
                                    .top, 18)
                        }
                    }
                    .id(item.id).transition(.opacity.combined(with: .offset(y: reduce ? 0 : 20)))
                    HStack(spacing: 18) {
                        Pill(
                            text: item.isSeries && item.previewEpisode == nil ? "Ver episódios" : "Assistir",
                            symbol: "play.fill", active: true
                        ) { Task { await cinema.play(item) } }
                        .prefersDefaultFocus(true, in: hero)
                        .focused($play)
                        SaveButton(item: item)
                        CircleButton(symbol: "info.circle", label: "Ver ficha") { cinema.open(item) }
                        if !item.isEpisode {
                            CircleButton(symbol: "text.badge.plus", label: "Adicionar à playlist") {
                                cinema.playlistItem = item
                            }
                        }
                    }.padding(.top, 34).padding(.leading, 5)
                }
                .frame(maxWidth: 935, alignment: .leading)
                if items.count > 1 {
                    contactSheet.frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .bottomTrailing)
                        .padding(.trailing, 28).padding(.bottom, 30)
                }
                if item.clip != nil {
                    PreviewButtons().frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topTrailing)
                        .padding(28)
                }
            }
            .frame(width: Lume.width, height: height)
            .focusSection().focusScope(hero)
            .onAppear { onScreen = true }
            .task {
                guard initialFocus else { return }
                try? await Task.sleep(for: .milliseconds(140))
                guard !Task.isCancelled else { return }
                play = true
                initialFocus = false
            }
            .onDisappear { onScreen = false }
            .onGeometryChange(for: Bool.self) { proxy in
                let r = proxy.frame(in: .global)
                return r.maxY > 320 && r.minY < 850
            } action: {
                visible = $0
            }
            .onPlayPauseCommand { Task { await cinema.play(item) } }
        }
    }
    private func titleSize(_ count: Int) -> CGFloat {
        count > 40 ? 75 : count > 23 ? 97 : count > 12 ? 126 : 158
    }
    private func photo(_ item: Title) -> some View {
        ZStack {
            Artwork(item.image, pixels: 1600)
            if visible && onScreen && cinema.previewAllowed && !reduce, let source = item.clip {
                Preview(source: source, audible: cinema.previewSound)
            }
            LinearGradient(
                stops: [
                    .init(color: .ink, location: 0), .init(color: .ink.opacity(0.58), location: 0.16),
                    .init(color: .clear, location: 0.52),
                ], startPoint: .leading, endPoint: .trailing)
            LinearGradient(
                colors: [Color(0x070707).opacity(0.7), .clear], startPoint: .bottom,
                endPoint: UnitPoint(x: 0.5, y: 0.7))
        }
        .frame(width: Lume.width * 0.77, height: height)
        .clipShape(RoundedRectangle(cornerRadius: 10))
        .id(item.id).transition(.opacity)
    }
    private var contactSheet: some View {
        HStack(spacing: 14) {
            ForEach(Array(items.prefix(5).enumerated()), id: \.element.id) { index, item in
                Button {
                    if index == selected { cinema.open(item) } else { change(index) }
                } label: {
                    Artwork(item.image, pixels: 280).frame(width: 98, height: 62)
                        .clipShape(RoundedRectangle(cornerRadius: 5))
                        .opacity(index == selected ? 1 : 0.75)
                        .overlay {
                            RoundedRectangle(cornerRadius: 6)
                                .stroke(
                                    index == selected ? Color.fire : .white.opacity(0.38),
                                    lineWidth: index == selected ? 3 : 1
                                )
                                .padding(index == selected ? -3 : 0)
                        }
                }
                .accessibilityLabel(item.display).focused($negative, equals: index)
                .buttonStyle(LumeButton(radius: 6, lift: 1.10))
            }
            CircleButton(symbol: "chevron.left", label: "Anterior", size: 48) { change(selected - 1) }
                .padding(.leading, 10)
            CircleButton(symbol: "chevron.right", label: "Próximo", size: 48) { change(selected + 1) }
        }
        .onChange(of: negative) { _, idx in if let idx { change(idx) } }
    }
    private func change(_ index: Int) {
        let count = min(5, items.count)
        guard count > 0 else { return }
        withAnimation(reduce ? nil : Lume.curve) { selected = (index + count) % count }
    }
}

struct PreviewButtons: View {
    @EnvironmentObject private var cinema: Cinema
    var body: some View {
        HStack(spacing: 16) {
            if cinema.previews {
                CircleButton(
                    symbol: cinema.previewSound ? "speaker.wave.2" : "speaker.slash", label: "Som da prévia",
                    size: 50
                ) {
                    cinema.previewSound.toggle()
                }
            }
            CircleButton(symbol: cinema.previews ? "pause.fill" : "play.fill", label: "Prévia", size: 50) {
                cinema.previews.toggle()
            }
        }
    }
}
struct SaveButton: View {
    let item: Title
    @EnvironmentObject private var cinema: Cinema
    @State private var saving = false
    var body: some View {
        let saved = cinema.saved[item.id] ?? item.isWatchlist ?? false
        CircleButton(
            symbol: saved ? "bookmark.fill" : "bookmark", label: saved ? "Remover da lista" : "Minha lista",
            filled: saved
        ) {
            guard !saving else { return }
            saving = true
            Task {
                await cinema.toggle(item)
                saving = false
            }
        }
    }
}
struct Tickets: View {
    let items: [Title]
    @EnvironmentObject private var cinema: Cinema
    @State private var index = 0
    var body: some View {
        let unit = (Lume.width - (items.isEmpty ? 32 : 48)) / (items.isEmpty ? 2.73 : 4.45)
        HStack(spacing: 16) {
            if let item = items[safe: index] ?? items.first {
                resume(item, width: unit * 1.72)
            }
            ticket("Explorar", "Fora da rota", unit, false)
            ticket("Astra", "Escolha por tempo", unit * 1.08, true)
            Button {
                Task { await cinema.surprise() }
            } label: {
                VStack(alignment: .leading, spacing: 20) {
                    Image(systemName: "dice").font(.system(size: 32)).foregroundStyle(Color.ember)
                    Text("Me surpreenda").font(.manrope(23, 700))
                }
                .padding(26).frame(width: unit * 0.65, height: 200, alignment: .bottomLeading)
                .overlay(RoundedRectangle(cornerRadius: 9).stroke(Color.rule))
            }.buttonStyle(LumeButton())
        }.focusSection()
    }
    private func ticket(_ label: String, _ name: String, _ width: CGFloat, _ astra: Bool) -> some View {
        Button {
            cinema.go(astra ? .astra : .explore)
        } label: {
            ZStack(alignment: .bottomLeading) {
                if astra {
                    Color.fire
                    Orbits().frame(width: 344, height: 344)
                        .mask(
                            LinearGradient(
                                colors: [.clear, .black], startPoint: .leading, endPoint: .trailing)
                        )
                        .offset(x: width - 296, y: 51)
                        .frame(width: width, height: 200, alignment: .bottomLeading)
                } else {
                    Artwork(nil)
                    LinearGradient(
                        colors: [Color(0x071a20).opacity(0.95), .clear], startPoint: .bottomLeading,
                        endPoint: .topTrailing)
                }
                VStack(alignment: .leading, spacing: 9) {
                    Folio(label)
                    Text(name).font(.manrope(31)).tracking(-1.3).lineLimit(2)
                }.padding(28)
            }
            .frame(width: width, height: 200).clipShape(RoundedRectangle(cornerRadius: 9))
            .overlay(alignment: .topTrailing) { Image(systemName: "arrow.up.right").padding(18) }
            .foregroundStyle(astra ? Color(0x21120c) : .paper)
        }.buttonStyle(LumeButton(lift: 1.025))
    }
    private func resume(_ item: Title, width: CGFloat) -> some View {
        HStack(spacing: 0) {
            Button {
                Task { await cinema.play(item) }
            } label: {
                HStack(spacing: 24) {
                    Image(systemName: "play.fill").font(.system(size: 20)).foregroundStyle(Color.ink)
                        .frame(width: 60, height: 60).background(Color.paper, in: Circle())
                    VStack(alignment: .leading, spacing: 11) {
                        Folio("Continue de onde parou", size: 14).foregroundStyle(Color(0xddd9cf))
                        Text(item.display).font(.manrope(29, 700)).lineLimit(2)
                        HStack(spacing: 13) {
                            let length = max(1, item.duration ?? 0)
                            ProgressView(value: min(1, max(0, item.elapsed / length))).tint(.fire).frame(
                                width: 105)
                            Text("restam \(max(1,Int(round((length-item.elapsed)/60)))) min")
                                .font(.manrope(16, 500)).foregroundStyle(Color.ash)
                        }
                    }
                    Spacer(minLength: 0)
                }
                .padding(26).frame(width: width - 82, height: 200)
                .background(alignment: .leading) {
                    Artwork(item.image).frame(width: width * 0.56)
                        .mask(
                            LinearGradient(
                                colors: [.black, .black.opacity(0.57), .clear], startPoint: .leading,
                                endPoint: .trailing))
                }
                .clipShape(RoundedRectangle(cornerRadius: 9))
            }.buttonStyle(LumeButton(lift: 1.02))
            if items.count > 1 {
                Divider().overlay(Color.rule)
                VStack(spacing: 19) {
                    CircleButton(symbol: "chevron.left", label: "Anterior", size: 46) {
                        index = (index + items.count - 1) % items.count
                    }
                    Folio("\(index+1) / \(items.count)", size: 13)
                    CircleButton(symbol: "chevron.right", label: "Próximo", size: 46) {
                        index = (index + 1) % items.count
                    }
                }.frame(width: 81)
            }
        }.frame(width: width, height: 200).background(Color(0x1c1c1b), in: RoundedRectangle(cornerRadius: 9))
    }
}
struct Orbits: View {
    var body: some View {
        Canvas { ctx, size in
            ctx.translateBy(x: size.width / 2, y: size.height / 2)
            for _ in 0..<40 {
                ctx.stroke(
                    Path(ellipseIn: CGRect(x: -151, y: -7, width: 302, height: 138)),
                    with: .color(Color(0x21120c).opacity(0.58)), lineWidth: 1.7)
                ctx.rotate(by: .degrees(4.5))
            }
        }
    }
}

struct Portals: View {
    let programme: Programme
    var large = false
    @EnvironmentObject private var cinema: Cinema
    var body: some View {
        let width =
            (Lume.width - CGFloat(programme.libraries.count) * 20) / CGFloat(programme.libraries.count + 1)
        HStack(spacing: 20) {
            portal(
                "Filmes", number: 1, source: (programme.films[safe: 1] ?? programme.films.first)?.image,
                width: width
            ) { cinema.go(.movies) }
            ForEach(Array(programme.libraries.enumerated()), id: \.element.id) { i, lib in
                let art = lib.items.dropFirst().first(where: { $0.backdrop != nil }) ?? lib.items.first
                portal(lib.name.translated, number: i + 2, source: art?.image ?? lib.cover, width: width) {
                    cinema.paths.append(.library(lib))
                }
            }
        }.focusSection()
    }
    func portal(_ label: String, number: Int, source: String?, width: CGFloat, action: @escaping () -> Void)
        -> some View
    {
        Button(action: action) {
            Artwork(source, pixels: 900, fallback: "filmes")
                .frame(width: width, height: large ? 510 : 274)
                .overlay(
                    LinearGradient(
                        colors: [.black.opacity(0.85), .clear, .black.opacity(0.4)], startPoint: .bottom,
                        endPoint: .top)
                )
                .overlay(alignment: .topLeading) { Folio(String(format: "%02d", number)).padding(25) }
                .overlay(alignment: .bottomLeading) { Display(label, size: 57).padding(24) }
                .overlay(alignment: .topTrailing) { Image(systemName: "arrow.up.right").padding(24) }
                .clipShape(RoundedRectangle(cornerRadius: 10))
        }.buttonStyle(LumeButton(lift: 1.035))
    }
}

struct Rail: View {
    let name: String
    let items: [Title]
    var spotlight = false
    var more: Route?
    @EnvironmentObject private var cinema: Cinema
    var body: some View {
        if !items.isEmpty {
            VStack(alignment: .leading, spacing: 26) {
                HStack {
                    Text(name).font(.manrope(35, 700)).tracking(-1.4)
                    Spacer()
                    if let more {
                        Button {
                            cinema.paths.append(more)
                        } label: {
                            Label("Ver tudo", systemImage: "arrow.right").font(.manrope(21)).foregroundStyle(
                                Color.ash
                            ).padding(8)
                        }.buttonStyle(LumeButton())
                    }
                }.padding(.horizontal, Lume.margin)
                ScrollView(.horizontal) {
                    LazyHStack(spacing: 22) {
                        ForEach(Array(items.unique.enumerated()), id: \.element.id) { i, item in
                            if spotlight {
                                Spotlight(item: item, wide: i % 4 == 0 || item.cover == nil)
                            } else {
                                Tile(item: item)
                            }
                        }
                    }.padding(.horizontal, Lume.margin)
                }.scrollIndicators(.hidden).scrollClipDisabled().focusSection()
            }.padding(.bottom, 62)
        }
    }
}

struct Tile: View {
    let item: Title
    var width: CGFloat = 395
    @EnvironmentObject private var cinema: Cinema
    @FocusState private var focused: Bool
    var body: some View {
        Button {
            cinema.open(item)
        } label: {
            VStack(alignment: .leading, spacing: 15) {
                ZStack(alignment: .bottomLeading) {
                    Artwork(item.image)
                    if focused && cinema.previewAllowed, let src = item.clip {
                        Preview(source: src, audible: false, delay: 0.9)
                    }
                    if item.elapsed > 0, let seconds = item.duration, seconds > 0 {
                        ProgressView(value: min(1, item.elapsed / seconds)).tint(.fire)
                    }
                }
                .frame(width: width, height: width * 0.5625)
                .clipShape(RoundedRectangle(cornerRadius: 9))
                Text(item.display).font(.manrope(23, 700)).tracking(-0.4).lineLimit(1)
                Text(item.info.prefix(3).joined(separator: "  ·  ")).font(.manrope(17, 500)).foregroundStyle(
                    Color.ash
                ).lineLimit(1).frame(height: 20)
            }.frame(width: width, alignment: .leading)
        }.buttonStyle(LumeButton(lift: 1.04)).focused($focused)
            .onPlayPauseCommand { Task { await cinema.play(item) } }
    }
}

struct Moods: View {
    @EnvironmentObject private var cinema: Cinema
    static let values = [
        ("world", "Outro mundo"), ("love", "Um romance"), ("road", "Na estrada"), ("edge", "Sob tensão"),
        ("laugh", "Me faz rir"), ("fear", "Quero sustos"),
    ]
    var body: some View {
        VStack(alignment: .leading, spacing: 25) {
            HStack {
                Text("Qual é o clima de hoje?").font(.manrope(35, 700)).tracking(-1.4)
                Spacer()
                Button {
                    cinema.go(.astra)
                } label: {
                    Text("Escolher por tempo  →").font(.manrope(22))
                }
                .buttonStyle(LumeButton())
            }
            HStack(spacing: 22) {
                ForEach(0..<4, id: \.self) { i in
                    MoodCard(index: i, label: Self.values[i].1) {
                        cinema.paths.append(.mood(Self.values[i].0))
                    }
                }
            }
        }.frame(width: Lume.width).padding(.bottom, 68).focusSection()
    }
}
