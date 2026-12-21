import SwiftUI

/// Bodoni's default line height on tvOS exceeds CSS line-height: 1.
/// Balance long titles at a word boundary, or a grapheme boundary for CJK.
struct CoverTitle: View {
    let title: String
    let size: CGFloat
    let width: CGFloat
    private func measure(_ text: String) -> CGFloat {
        let face = UIFont(name: "BodoniModa500-Regular", size: size) ?? .systemFont(ofSize: size)
        return (text as NSString).size(withAttributes: [.font: face, .kern: -size * 0.06]).width
    }
    private var lines: [String] {
        guard measure(title) > width, title.count > 1 else { return [title] }
        let words = title.split(separator: " ").map(String.init)
        let parts = words.count < 2 ? title.map(String.init) : words
        let joiner = words.count < 2 ? "" : " "
        guard parts.count > 1 else { return [title] }
        var start = 1
        var end = parts.count - 1
        while start < end {
            let middle = (start + end) / 2
            let a = measure(parts.prefix(middle).joined(separator: joiner))
            let b = measure(parts.dropFirst(middle).joined(separator: joiner))
            if a < b { start = middle + 1 } else { end = middle }
        }
        let candidates = [max(1, start - 1), start].map { i in
            [parts.prefix(i).joined(separator: joiner), parts.dropFirst(i).joined(separator: joiner)]
        }
        return candidates.min { a, b in
            max(measure(a[0]), measure(a[1])) < max(measure(b[0]), measure(b[1]))
        } ?? [title]
    }
    var body: some View {
        let rows = lines
        let widest = max(1, rows.map(measure).max() ?? 1)
        let adjusted = min(size, rows.count == 1 ? size : 117, size * width / widest)
        VStack(alignment: .leading, spacing: 0) {
            ForEach(Array(rows.enumerated()), id: \.offset) { index, line in
                let words = line.split(separator: " ")
                let ending = index + 1 == rows.count ? String(words.last ?? "") : ""
                let prefix = String(line.dropLast(ending.count))
                (Text(prefix).font(.bodoni(adjusted)) + Text(ending).font(.bodoni(adjusted, italic: true)))
                    .tracking(-adjusted * 0.062).lineLimit(1).minimumScaleFactor(0.7)
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(width: width, height: adjusted * 1.01, alignment: .leading)
            }
        }.padding(.vertical, 10).accessibilityElement(children: .ignore).accessibilityLabel(title)
    }
}

struct Spotlight: View {
    let item: Title
    let wide: Bool
    @FocusState private var focused: Bool
    @EnvironmentObject private var cinema: Cinema
    var body: some View {
        Button {
            cinema.open(item)
        } label: {
            ZStack(alignment: .bottomLeading) {
                Artwork(wide ? item.image : item.cover, pixels: wide ? 980 : 520)
                if focused, cinema.previewAllowed, let src = item.clip {
                    Preview(source: src, audible: false, delay: 0.9)
                }
                if wide || focused {
                    LinearGradient(
                        colors: [.black.opacity(0.94), .clear], startPoint: .bottom, endPoint: .center)
                    VStack(alignment: .leading, spacing: 7) {
                        if let reason = item.reason, wide {
                            Folio(reason.translated, size: 14).foregroundStyle(Color.ember)
                        }
                        Text(item.display).font(wide ? .bodoni(48) : .manrope(22, 700))
                            .tracking(wide ? -2 : -0.5).lineLimit(2).minimumScaleFactor(0.75)
                        if wide { Meta(item: item) }
                    }.padding(wide ? 30 : 16)
                }
            }.frame(width: wide ? 723 : 280, height: 420).clipShape(RoundedRectangle(cornerRadius: 10))
        }.buttonStyle(LumeButton(lift: 1.026)).focused($focused)
            .accessibilityLabel(item.display)
            .onPlayPauseCommand { Task { await cinema.play(item) } }
    }
}

struct MoodCard: View {
    let index: Int
    let label: String
    let action: () -> Void
    var body: some View {
        Button(action: action) {
            ZStack(alignment: .bottomLeading) {
                if let file = Bundle.main.url(forResource: "filmes", withExtension: "webp"),
                    let image = UIImage(contentsOfFile: file.path)
                {
                    Image(uiImage: image).resizable().frame(width: 1099, height: 608)
                        .offset(x: index % 2 == 0 ? 277 : -277, y: index < 2 ? 204 : 0)
                        .frame(width: 404, height: 200)
                }
                LinearGradient(colors: [.black.opacity(0.85), .clear], startPoint: .bottom, endPoint: .top)
                HStack {
                    Text(label).font(.manrope(31, 700)).tracking(-1)
                    Spacer()
                    Image(systemName: "arrow.up.right")
                }.padding(23)
            }.frame(width: 404, height: 200).clipShape(RoundedRectangle(cornerRadius: 9))
        }.buttonStyle(LumeButton())
    }
}

struct Billboard: View {
    let id: String
    let name: String
    let items: [Title]
    var total: Int?
    @EnvironmentObject private var cinema: Cinema
    var body: some View {
        if !items.isEmpty {
            Button {
                cinema.paths.append(.rail(id, name))
            } label: {
                HStack(spacing: 0) {
                    VStack(alignment: .leading, spacing: 14) {
                        Folio("Coleção").foregroundStyle(Color.ember)
                        Display(name, size: 67)
                        let year = items.compactMap(\.date).min().map { " · desde " + $0.prefix(4) } ?? ""
                        Text("\(total ?? items.count) títulos" + year).foregroundStyle(Color.ash)
                        Text("Abrir a coleção   →").font(.manrope(22, 700))
                    }.padding(.horizontal, 44).frame(width: 560, alignment: .leading)
                    HStack(spacing: 6) {
                        ForEach(items.unique.prefix(5)) { item in
                            Artwork(item.image).frame(height: 380)
                                .rotationEffect(.degrees(-7)).scaleEffect(1.12)
                        }
                    }.clipped().mask(
                        LinearGradient(
                            colors: [.clear, .black], startPoint: .leading,
                            endPoint: UnitPoint(x: 0.12, y: 0.5)))
                }
                .frame(width: Lume.width, height: 380).background(Color(0x191917))
                .clipShape(RoundedRectangle(cornerRadius: 12))
            }.buttonStyle(LumeButton(lift: 1.012)).padding(.bottom, 66)
        }
    }
}
