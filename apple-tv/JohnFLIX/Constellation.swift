import SwiftUI

struct Constellation: View {
    var seed: Title?
    @EnvironmentObject private var cinema: Cinema
    @State private var graph: Network?
    @State private var history: [String] = []
    @State private var failed: String?
    @State private var busy = false
    @FocusState private var node: Int?
    @Environment(\.accessibilityReduceMotion) private var reduce
    private let points: [CGPoint] = [
        .init(x: 465, y: 219), .init(x: 912, y: 165), .init(x: 1360, y: 219), .init(x: 1542, y: 475),
        .init(x: 1360, y: 733), .init(x: 912, y: 783), .init(x: 465, y: 733), .init(x: 282, y: 475),
    ]
    private let centre = CGPoint(x: 912, y: 475)
    var body: some View {
        ZStack {
            RadialGradient(
                colors: [Color(0x332726), Color(0x151314), .ink], center: .center, startRadius: 10,
                endRadius: 880)
            if let graph {
                field(graph)
                VStack {
                    HStack {
                        Edition(label: "Explorar")
                        Spacer()
                        Pill(text: "Outra órbita", symbol: "shuffle") { Task { await load(nil) } }
                    }
                    Spacer()
                    console(graph)
                }.padding(.horizontal, Lume.margin).padding(.vertical, 45)
            } else if let failed {
                Retry(message: failed) { Task { await load(seed?.id) } }
            } else {
                ProgressView()
            }
        }.frame(width: 1824, height: 1080).ignoresSafeArea()
            .task { if graph == nil { await load(seed?.id) } }
    }
    private func field(_ graph: Network) -> some View {
        ZStack {
            Canvas { ctx, size in
                for i in 0..<170 {
                    let x = Double(i * 19463 % 1824)
                    let y = Double(i * i * 227 % 1080)
                    ctx.fill(
                        Path(ellipseIn: .init(x: x, y: y, width: 2, height: 2)),
                        with: .color(.paper.opacity(0.29)))
                }
                for i in points.indices where i < graph.neighbors.count {
                    var p = Path()
                    p.move(to: centre)
                    let point = points[i]
                    p.addQuadCurve(
                        to: point,
                        control: .init(x: (point.x + centre.x) / 2 + 48, y: (point.y + centre.y) / 2 - 56))
                    ctx.stroke(
                        p, with: .color(node == i ? .fire : .paper.opacity(0.4)), lineWidth: node == i ? 3 : 1
                    )
                }
            }
            Button {
                cinema.open(graph.center)
            } label: {
                card(graph.center, central: true)
            }
            .buttonStyle(LumeButton()).focused($node, equals: -1).position(centre)
            ForEach(Array(graph.neighbors.prefix(8).enumerated()), id: \.element.id) { i, neighbor in
                Button {
                    Task { await load(neighbor.id) }
                } label: {
                    card(neighbor, central: false)
                        .rotation3DEffect(
                            .degrees(node == i || reduce ? 0 : (points[i].x - 912) / 39), axis: (0, 1, 0)
                        )
                        .scaleEffect(node == i && !reduce ? 1.1 : 1)
                        .animation(Lume.curve, value: node)
                }.buttonStyle(LumeButton()).focused($node, equals: i).position(points[i])
                    .onPlayPauseCommand { cinema.open(neighbor) }
            }
        }
    }
    private func card(_ item: Title, central: Bool) -> some View {
        Artwork(item.image, pixels: central ? 900 : 480)
            .frame(width: central ? 460 : 284, height: central ? 270 : 157)
            .overlay(
                LinearGradient(
                    colors: [.black.opacity(0.94), .clear], startPoint: .bottom, endPoint: .center)
            )
            .overlay(alignment: .bottomLeading) {
                Text(item.display).lineLimit(1).font(.manrope(central ? 29 : 20, 700)).padding(16)
            }.clipShape(RoundedRectangle(cornerRadius: 11))
    }
    private func console(_ graph: Network) -> some View {
        let selected = graph.neighbors[safe: node ?? -1] ?? graph.center
        return HStack(spacing: 30) {
            if history.count > 1 {
                CircleButton(symbol: "arrow.left", label: "Voltar à órbita anterior") {
                    Task { await load(history[history.count - 2], back: true) }
                }
            }
            VStack(alignment: .leading, spacing: 8) {
                Folio("Fora da rota").foregroundStyle(Color.ember)
                Text(selected.display).lineLimit(1).font(.manrope(31, 700))
            }
            Spacer()
            Text((selected.connections ?? []).map(\.translated).joined(separator: " · ")).lineLimit(1)
                .foregroundStyle(Color.ash)
            Pill(text: "Ver ficha", symbol: "arrow.up.right", active: true) { cinema.open(selected) }
        }
    }
    private func load(_ id: String?, back: Bool = false) async {
        guard !busy else { return }
        busy = true
        defer { busy = false }
        do {
            let value: Network = try await cinema.api.get(
                "/discovery/network/", id.map { ["hash": $0] } ?? [:])
            if back { history.removeLast() } else { history.append(value.center.id) }
            withAnimation(reduce ? nil : Lume.curve) { graph = value }
            node = -1
        } catch {
            failed = error.localizedDescription
            cinema.handle(error)
        }
    }
}
