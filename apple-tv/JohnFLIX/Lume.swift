import ImageIO
import SwiftUI

extension Color {
    init(_ rgb: Int) {
        self.init(
            .sRGB, red: Double(rgb >> 16 & 255) / 255, green: Double(rgb >> 8 & 255) / 255,
            blue: Double(rgb & 255) / 255)
    }
    static let ink = Color(0x0e0e0e)
    static let paper = Color(0xfffbf3)
    static let fire = Color(0xff693d)
    static let ember = Color(0xff946d)
    static let ash = Color(0xb8b9b6)
    static let rule = Color.paper.opacity(0.15)
}
extension Font {
    static func manrope(_ size: CGFloat, _ weight: Int = 600) -> Font {
        .custom("Manrope\(weight)-Regular", fixedSize: size)
    }
    static func bodoni(_ size: CGFloat, italic: Bool = false) -> Font {
        .custom(italic ? "BodoniModa450-Italic" : "BodoniModa500-Regular", fixedSize: size)
    }
}
enum Lume {
    static let spine: CGFloat = 96
    static let margin: CGFloat = 71
    static let width: CGFloat = 1920 - spine - 2 * margin
    static let curve = Animation.timingCurve(0.18, 0.82, 0.21, 1, duration: 0.44)
    static func registerFonts() {
        for url in Bundle.main.urls(forResourcesWithExtension: "ttf", subdirectory: nil) ?? [] {
            CTFontManagerRegisterFontsForURL(url as CFURL, .process, nil)
        }
    }
}

struct Display: View {
    let title: String
    let size: CGFloat
    init(_ title: String, size: CGFloat = 94) {
        self.title = title
        self.size = size
    }
    var body: some View {
        let words = title.split(separator: " ")
        let prefix = words.dropLast().joined(separator: " ")
        let last = String(words.last ?? "")
        (Text(prefix.isEmpty ? "" : prefix + " ").font(.bodoni(size))
            + Text(last).font(.bodoni(size, italic: true)))
            .tracking(-size * 0.055)
            .lineSpacing(-size * 0.18)
            .lineLimit(2).minimumScaleFactor(0.52)
            .padding(.trailing, size * 0.1)
            .accessibilityLabel(title)
    }
}
struct Folio: View {
    let value: String
    var size: CGFloat = 15
    init(_ value: String, size: CGFloat = 15) {
        self.value = value
        self.size = size
    }
    var body: some View {
        Text(value.uppercased()).font(.system(size: size, weight: .medium, design: .monospaced))
            .tracking(size * 0.14).lineLimit(1)
    }
}

struct Monogram: Shape {
    func path(in rect: CGRect) -> Path {
        var p = Path()
        p.move(to: .init(x: 18, y: 1))
        p.addLine(to: .init(x: 29, y: 1))
        p.addLine(to: .init(x: 22.6, y: 22.8))
        p.addCurve(to: .init(x: 7.9, y: 34), control1: .init(x: 20.4, y: 30), control2: .init(x: 14.8, y: 34))
        p.addLine(to: .init(x: 0, y: 34))
        p.addLine(to: .init(x: 3.1, y: 24))
        p.addLine(to: .init(x: 8.2, y: 24))
        p.addCurve(
            to: .init(x: 13, y: 20.1), control1: .init(x: 10.7, y: 24), control2: .init(x: 12.2, y: 22.6))
        p.closeSubpath()
        p.move(to: .init(x: 31.4, y: 1))
        p.addLine(to: .init(x: 35, y: 1))
        p.addLine(to: .init(x: 28.3, y: 24))
        p.addCurve(
            to: .init(x: 12.8, y: 35), control1: .init(x: 26.1, y: 31.6), control2: .init(x: 21, y: 35))
        p.addCurve(
            to: .init(x: 24.8, y: 22.5), control1: .init(x: 19, y: 32.8), control2: .init(x: 23, y: 28.6))
        p.closeSubpath()
        p.move(to: .init(x: 7, y: 1))
        p.addLine(to: .init(x: 15.5, y: 1))
        p.addLine(to: .init(x: 12, y: 13))
        p.addLine(to: .init(x: 4, y: 8.7))
        p.closeSubpath()
        return p.applying(.init(scaleX: rect.width / 35, y: rect.height / 35))
    }
}
struct Logo: View {
    var size: CGFloat = 32
    var body: some View {
        HStack(spacing: size * 0.26) {
            Monogram().fill(Color.fire).frame(width: size * 1.08, height: size * 1.08)
            (Text("John").font(.manrope(size)) + Text("FLIX").font(.manrope(size, 800)))
                .tracking(-size * 0.072)
        }.accessibilityElement(children: .combine)
    }
}
struct Iris: View {
    var size: CGFloat = 46
    @Environment(\.accessibilityReduceMotion) private var reduce
    @State private var turning = false
    var body: some View {
        ZStack {
            ForEach(0..<24, id: \.self) { i in
                Rectangle().frame(width: size * (i.isMultiple(of: 2) ? 0.045 : 0.032), height: size * 0.32)
                    .offset(y: -size * 0.318).rotationEffect(.degrees(Double(i * 15)))
            }
        }
        .frame(width: size, height: size).foregroundStyle(Color.fire)
        .rotationEffect(.degrees(turning ? 360 : 0))
        .onAppear {
            if !reduce {
                withAnimation(.linear(duration: 50).repeatForever(autoreverses: false)) { turning = true }
            }
        }.accessibilityHidden(true)
    }
}
struct Edition: View {
    let label: String
    var body: some View {
        HStack(spacing: 18) {
            Iris()
            Folio(label.translated, size: 16)
            Rectangle().frame(width: 64, height: 1).opacity(0.46)
        }.foregroundStyle(Color(0xffdecf))
    }
}
struct Meta: View {
    let item: Title
    var body: some View {
        HStack(spacing: 14) {
            ForEach(Array(item.info.enumerated()), id: \.offset) { i, label in
                if i != 0 { Circle().fill(Color.ember).frame(width: 5, height: 5) }
                Text(label).font(.manrope(20))
            }
        }.lineLimit(1)
    }
}

private actor ArtworkCache {
    static let shared = ArtworkCache()
    private var loading = [String: Task<UIImage?, Never>]()
    private let images = NSCache<NSString, UIImage>()
    init() { images.totalCostLimit = 96 * 1024 * 1024 }

    func load(_ url: URL, pixels: Int) async -> UIImage? {
        let key = "\(pixels)-\(url.absoluteString)"
        if let image = images.object(forKey: key as NSString) { return image }
        if let task = loading[key] { return await task.value }
        let task = Task<UIImage?, Never> {
            guard let (data, response) = try? await URLSession.shared.data(from: url),
                (response as? HTTPURLResponse)?.statusCode == 200,
                let source = CGImageSourceCreateWithData(data as CFData, nil),
                let cg = CGImageSourceCreateThumbnailAtIndex(
                    source, 0,
                    [
                        kCGImageSourceCreateThumbnailFromImageAlways: true,
                        kCGImageSourceShouldCacheImmediately: true,
                        kCGImageSourceCreateThumbnailWithTransform: true,
                        kCGImageSourceThumbnailMaxPixelSize: pixels,
                    ] as CFDictionary)
            else { return nil }
            return UIImage(cgImage: cg)
        }
        loading[key] = task
        let image = await task.value
        if let image, let cg = image.cgImage {
            images.setObject(image, forKey: key as NSString, cost: cg.bytesPerRow * cg.height)
        }
        loading[key] = nil
        return image
    }
}

struct Artwork: View {
    let source: String?
    var pixels = 640
    var fallback = "lume"
    @State private var image: UIImage?
    @State private var failed = false
    init(_ source: String?, pixels: Int = 640, fallback: String = "lume") {
        self.source = source
        self.pixels = pixels
        self.fallback = fallback
    }
    var body: some View {
        GeometryReader { proxy in
            ZStack {
                Color(0x1c1c1b)
                if let image {
                    Image(uiImage: image).resizable().scaledToFill().transition(.opacity)
                } else if source == nil || failed {
                    if let file = Bundle.main.url(forResource: fallback, withExtension: "webp"),
                        let content = UIImage(contentsOfFile: file.path)
                    {
                        Image(uiImage: content).resizable().scaledToFill()
                    }
                }
            }
            .frame(width: proxy.size.width, height: proxy.size.height).clipped()
        }
        .task(id: source) {
            image = nil
            failed = false
            guard let source, let url = URL(string: source), url.scheme == "https" || url.scheme == "http"
            else {
                failed = true
                return
            }
            let loaded = await ArtworkCache.shared.load(url, pixels: pixels)
            guard !Task.isCancelled else { return }
            withAnimation(.easeOut(duration: 0.32)) {
                image = loaded
                failed = loaded == nil
            }
        }
        .accessibilityHidden(true)
    }
}

struct LumeButton: ButtonStyle {
    var radius: CGFloat = 10
    var lift: CGFloat = 1.045
    var showBorder = true
    func makeBody(configuration: Configuration) -> some View {
        Feedback(label: configuration.label, pressed: configuration.isPressed, style: self)
    }
    private struct Feedback: View {
        let label: ButtonStyleConfiguration.Label
        let pressed: Bool
        let style: LumeButton
        @Environment(\.isFocused) private var focused
        @Environment(\.accessibilityReduceMotion) private var reduce
        var body: some View {
            label.contentShape(Rectangle())
                .overlay {
                    if focused && style.showBorder {
                        RoundedRectangle(cornerRadius: style.radius + 3)
                            .stroke(Color.paper, lineWidth: 3).padding(-5)
                    }
                }
                .scaleEffect(reduce ? 1 : pressed ? 0.96 : focused ? style.lift : 1)
                .shadow(color: .black.opacity(focused ? 0.4 : 0), radius: 18, y: 8)
                .animation(.easeOut(duration: 0.18), value: focused)
                .animation(.easeOut(duration: 0.12), value: pressed)
        }
    }
}
struct CircleButton: View {
    let symbol: String
    let label: String
    var filled = false
    var size: CGFloat = 60
    let action: () -> Void
    var body: some View {
        Button(action: action) {
            Image(systemName: symbol).font(.system(size: size * 0.41, weight: .medium))
                .frame(width: size, height: size)
                .foregroundStyle(filled ? Color.fire : .paper)
                .background(Color(0x191917).opacity(0.76), in: Circle())
                .overlay(Circle().stroke(.white.opacity(0.26), lineWidth: 1.5))
        }
        .buttonStyle(LumeButton(radius: size / 2, lift: 1.08))
        .accessibilityLabel(label)
    }
}
struct CapsuleLabel: View {
    let text: String
    var symbol: String?
    var active = false
    var body: some View {
        HStack(spacing: 12) {
            if let symbol { Image(systemName: symbol).font(.system(size: 22, weight: .semibold)) }
            Text(text).font(.manrope(22, 800)).lineLimit(1)
        }
        .padding(.horizontal, 32).frame(height: 62)
        .foregroundStyle(active ? Color(0x1d100b) : .paper)
        .background(active ? Color.fire : Color(0x242321), in: Capsule())
    }
}
struct Pill: View {
    let text: String
    var symbol: String?
    var active = false
    let action: () -> Void
    var body: some View {
        Button(action: action) { CapsuleLabel(text: text, symbol: symbol, active: active) }
            .buttonStyle(LumeButton(radius: 34))
    }
}
