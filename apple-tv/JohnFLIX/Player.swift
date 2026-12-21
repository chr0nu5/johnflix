import AVKit
import SwiftUI

private final class VideoSurface: UIView {
    override class var layerClass: AnyClass { AVPlayerLayer.self }
    var playerLayer: AVPlayerLayer { layer as! AVPlayerLayer }
}

struct Preview: View {
    let source: String
    let audible: Bool
    var delay = 3.2
    @Environment(\.scenePhase) private var scene
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var player: AVPlayer?
    @State private var visible = false

    var body: some View {
        ZStack {
            if let player {
                Surface(player: player).opacity(visible ? 1 : 0)
            } else {
                Color.clear
            }
        }
        .allowsHitTesting(false)
        .task(id: source + (scene == .active ? "active" : "inactive")) {
            guard scene == .active, !reduceMotion, let url = URL(string: source) else { return }
            do {
                try await Task.sleep(for: .seconds(delay))
                let asset = AVURLAsset(url: url)
                let length = try await asset.load(.duration).seconds
                guard length.isFinite, length > 0, !Task.isCancelled else { return }
                let start = max(0, length * 2 / 3 - 6)
                let end = min(length, length * 2 / 3 + 6)
                let item = AVPlayerItem(asset: asset)
                item.preferredPeakBitRate = 2_500_000
                item.preferredForwardBufferDuration = 4
                let preview = AVPlayer(playerItem: item)
                preview.isMuted = !audible
                player = preview
                defer {
                    preview.pause()
                    preview.replaceCurrentItem(with: nil)
                    if player === preview {
                        player = nil
                        visible = false
                    }
                }
                let position = CMTime(seconds: start, preferredTimescale: 600)
                await preview.seek(to: position, toleranceBefore: .zero, toleranceAfter: .zero)
                try Task.checkCancellation()
                preview.play()
                while !Task.isCancelled && item.status != .failed {
                    try await Task.sleep(for: .milliseconds(100))
                    if preview.timeControlStatus == .playing && !visible {
                        withAnimation(.easeIn(duration: 0.52)) { visible = true }
                    }
                    if preview.currentTime().seconds >= end - 0.12 {
                        await preview.seek(to: position, toleranceBefore: .zero, toleranceAfter: .zero)
                        try Task.checkCancellation()
                        preview.play()
                    }
                }
            } catch { /* The artwork stays visible when no compatible preview is available. */  }
        }
        .onChange(of: audible) { _, enabled in player?.isMuted = !enabled }
        .onDisappear { player?.pause() }
    }
    private struct Surface: UIViewRepresentable {
        let player: AVPlayer
        func makeUIView(context: Context) -> VideoSurface {
            let view = VideoSurface()
            view.playerLayer.videoGravity = .resizeAspectFill
            return view
        }
        func updateUIView(_ view: VideoSurface, context: Context) {
            view.playerLayer.player = player
        }
        static func dismantleUIView(_ view: VideoSurface, coordinator: ()) { view.playerLayer.player = nil }
    }
}

private struct NativePlayer: UIViewControllerRepresentable {
    let player: AVPlayer
    var trackName: String?
    @Binding var captionsEnabled: Bool
    let showNext: Bool
    let playNext: () -> Void
    let cancelNext: () -> Void
    func makeUIViewController(context: Context) -> AVPlayerViewController {
        let controller = AVPlayerViewController()
        controller.player = player
        controller.showsPlaybackControls = true
        if let trackName {
            let button = UIAction(
                title: "Legendas · " + trackName, image: UIImage(systemName: "captions.bubble"),
                state: captionsEnabled ? .on : .off
            ) { _ in captionsEnabled.toggle() }
            controller.transportBarCustomMenuItems = [button]
        }
        return controller
    }
    func updateUIViewController(_ controller: AVPlayerViewController, context: Context) {
        (controller.transportBarCustomMenuItems.first as? UIAction)?.state = captionsEnabled ? .on : .off
        // Keep the remote's focus stable as the countdown changes.
        let showingActions = !controller.contextualActions.isEmpty
        guard showNext != showingActions else { return }
        controller.contextualActions = showNext ? [
            UIAction(title: "Cancelar", image: UIImage(systemName: "xmark")) {
                [cancelNext] _ in cancelNext()
            },
            UIAction(title: "Assistir agora", image: UIImage(systemName: "forward.end.fill")) {
                [playNext] _ in playNext()
            },
        ] : []
    }
    static func dismantleUIViewController(_ controller: AVPlayerViewController, coordinator: ()) {
        controller.player?.pause()
        controller.player = nil
    }
}

private struct NextEpisodeCard: View {
    let prompt: EpisodePrompt
    private var episode: MediaRef { prompt.episode }

    var body: some View {
        HStack(spacing: 21) {
            Artwork(episode.cover?.nonempty, pixels: 380)
                .frame(width: 165, height: 100).clipShape(RoundedRectangle(cornerRadius: 9))
            VStack(alignment: .leading, spacing: 7) {
                HStack(spacing: 13) {
                    Folio("Próximo episódio", size: 16).foregroundStyle(Color.ember)
                    if let season = episode.seasonNumber, let number = episode.number {
                        Folio("T\(season) E\(number)", size: 16).foregroundStyle(Color.ash)
                    }
                }.fixedSize(horizontal: true, vertical: false)
                Display(episode.title?.nonempty ?? "Episódio \(episode.number ?? 1)", size: 34)
            }.frame(width: 348, alignment: .leading)
            if let seconds = prompt.countdown {
                ZStack {
                    Circle().stroke(Color.rule, lineWidth: 4)
                    Circle().trim(from: 0, to: Double(seconds) / 10)
                        .stroke(Color.fire, style: StrokeStyle(lineWidth: 4, lineCap: .round))
                        .rotationEffect(.degrees(-90))
                    Text("\(seconds)").font(.manrope(25, 700)).monospacedDigit()
                }
                .frame(width: 57, height: 57).padding(.trailing, 10)
                .accessibilityLabel("Começa em \(seconds) segundos")
            }
        }
        .padding(16).foregroundStyle(Color.paper)
        .background(Color.ink.opacity(0.93), in: RoundedRectangle(cornerRadius: 18))
        .overlay(RoundedRectangle(cornerRadius: 18).strokeBorder(Color.rule))
        .padding(.top, 54).padding(.trailing, 75)
        .allowsHitTesting(false)
    }
}

struct PlayerScreen: View {
    @State private var current: Title
    @State private var showCaptions = true
    let api: API

    @State private var programme: [Title]
    private let special: Bool
    init(item: Title, api: API, programme: [Title]) {
        _programme = State(initialValue: Array(programme.dropFirst()))
        special = !programme.isEmpty
        _current = State(initialValue: item)
        self.api = api
    }

    var body: some View {
        // Keep the same presentation, but scope observers, saves and tracks to one video.
        Playback(item: current, api: api, showCaptions: $showCaptions, special: special, queued: programme.first) { title in
            if !programme.isEmpty { programme.removeFirst() }
            current = title
        }
            .id(current.id)
    }
}

private struct Playback: View {
    private enum Phase { case playing, advancing, failed, nextFailed, ended }
    let item: Title
    let api: API
    @Binding var showCaptions: Bool
    let special: Bool
    let queued: Title?
    let advance: (Title) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var player = AVPlayer()
    @State private var phase = Phase.playing
    @State private var prompt: EpisodePrompt?
    @State private var cancelled = false
    @State private var prepared: Title?
    @State private var cues: [Caption] = []
    @State private var caption = ""
    @State private var ready = false
    @State private var lastSave: Task<Void, Never>?
    private var next: MediaRef? { cancelled || special ? nil : item.successor }

    var body: some View {
        ZStack {
            Color.black.ignoresSafeArea()
            if phase == .failed || phase == .nextFailed {
                Retry(message: phase == .nextFailed
                    ? "Não foi possível carregar o próximo episódio."
                    : "Não foi possível reproduzir este arquivo na Apple TV.") {
                    phase = phase == .nextFailed ? .advancing : .playing
                }
            } else {
                NativePlayer(
                    player: player,
                    trackName: item.subtitle?.url == nil ? nil : item.subtitle?.label ?? "VTT",
                    captionsEnabled: $showCaptions,
                    showNext: prompt != nil,
                    playNext: { if prompt != nil { finish() } },
                    cancelNext: {
                        guard prompt != nil else { return }
                        cancelled = true
                        prompt = nil
                        prepared = nil
                    }
                ).ignoresSafeArea()
                if ready && showCaptions && !caption.isEmpty {
                    Text(caption).multilineTextAlignment(.center).font(.manrope(40))
                        .padding(.horizontal, 20).padding(.vertical, 7).background(.black.opacity(0.72))
                        .frame(maxWidth: 1550, maxHeight: .infinity, alignment: .bottom)
                        .padding(.bottom, 100).allowsHitTesting(false)
                }
                if !ready && phase != .ended { ProgressView() }
            }
        }
        .overlay(alignment: .topTrailing) {
            if let prompt { NextEpisodeCard(prompt: prompt).transition(.opacity) }
        }
        .animation(.easeOut(duration: 0.25), value: prompt != nil)
        .onExitCommand { phase = .ended; dismiss() }
        .task(id: phase) {
            switch phase {
            case .playing: await start()
            case .advancing: await playNext()
            default: break
            }
        }
        .task(id: prompt?.episode.hash) {
            // Fetch metadata only. No second video stream during the credits.
            guard let hash = prompt?.episode.hash, prepared == nil else { return }
            let title = try? await api.playable(hash, episode: true)
            if !Task.isCancelled { prepared = title }
        }
        .task {
            guard let source = item.subtitle?.url, let url = URL(string: source),
                ["https", "http"].contains(url.scheme),
                let (data, response) = try? await URLSession.shared.data(from: url),
                (response as? HTTPURLResponse)?.statusCode == 200,
                data.count < 4_000_000, let text = String(data: data, encoding: .utf8)
            else { return }
            cues = await Task.detached(priority: .utility) { Caption.parse(text) }.value
            guard !cues.isEmpty else { return }
            while !Task.isCancelled {
                let time = player.currentTime().seconds + (item.subtitle?.timeOffset ?? 0)
                let line = Caption.active(cues, at: time)
                if line != caption { caption = line }
                try? await Task.sleep(for: .milliseconds(90))
            }
        }
        .onReceive(NotificationCenter.default.publisher(for: .AVPlayerItemDidPlayToEndTime)) { note in
            guard let current = player.currentItem, (note.object as? AVPlayerItem) === current else { return }
            finish()
        }
        .onReceive(NotificationCenter.default.publisher(for: .AVPlayerItemFailedToPlayToEndTime)) { note in
            if phase == .playing, let current = player.currentItem, (note.object as? AVPlayerItem) === current {
                prompt = nil
                phase = .failed
            }
        }
        .onDisappear {
            player.pause()
            reportPlayback()
            save()
            player.replaceCurrentItem(with: nil)
        }
    }
    private func reportPlayback() {
        let events = player.currentItem?.accessLog()?.events ?? []
        let seconds = events.reduce(0.0) { $0 + max(0, $1.durationWatched) }
        let failed = phase == .failed
        guard seconds > 0 || failed else { return }
        let startup = events.first?.startupTime ?? -1
        let hash = item.hash
        Task {
            var body: [String: Any] = ["client": "tvOS", "hash": hash, "failed": failed,
                "played_ms": Int(min(seconds, 86400) * 1000), "surface": special ? "matinee" : "other"]
            if startup >= 0 && startup < 3600 { body["startup_ms"] = Int(startup * 1000) }
            try? await api.post("/cinema/quality/", body)
        }
    }

    private func finish() {
        guard ready, phase == .playing else { return }
        player.pause()
        save()
        ready = false
        prompt = nil
        if let queued {
            phase = .ended
            advance(queued)
        } else if next != nil {
            phase = .advancing
        } else {
            phase = .ended
            dismiss()
        }
    }
    private func playNext() async {
        guard let next else { return }
        do {
            let title: Title
            if let prepared { title = prepared }
            else { title = try await api.playable(next.hash, episode: true) }
            try Task.checkCancellation()
            guard phase == .advancing else { return }
            advance(title)
        } catch {
            if !Task.isCancelled && phase == .advancing { phase = .nextFailed }
        }
    }
    private func start() async {
        guard let src = item.clip, let url = URL(string: src) else {
            phase = .failed
            return
        }
        ready = false
        let video = AVPlayerItem(url: url)
        let title = AVMutableMetadataItem()
        title.identifier = .commonIdentifierTitle
        title.value = item.display as NSString
        title.extendedLanguageTag = "und"
        video.externalMetadata = [title]
        player.replaceCurrentItem(with: video)
        do {
            var ticks = 0
            while video.status == .unknown && ticks < 250 {
                try await Task.sleep(for: .milliseconds(120))
                ticks += 1
            }
            guard video.status == .readyToPlay else {
                phase = .failed
                return
            }
            if item.elapsed > 1 && item.elapsed < video.duration.seconds * 0.95 {
                await player.seek(to: CMTime(seconds: item.elapsed, preferredTimescale: 600))
            }
            try Task.checkCancellation()
            ready = true
            player.play()
            let updatesPerSecond = next == nil ? 1 : 4
            ticks = 0
            while phase == .playing {
                try await Task.sleep(for: .milliseconds(1000 / updatesPerSecond))
                if video.status == .failed {
                    prompt = nil
                    phase = .failed
                    return
                }
                if let next {
                    let value = EpisodePrompt(next, time: player.currentTime().seconds, duration: video.duration.seconds)
                    if value != prompt { prompt = value }
                }
                ticks += 1
                if ticks % (12 * updatesPerSecond) == 0 && player.rate > 0 { save() }
            }
        } catch { player.pause() }
    }
    private func save() {
        let seconds = player.currentTime().seconds
        guard ready, seconds.isFinite, seconds > 0 else { return }
        let prior = lastSave
        let hash = item.id
        lastSave = Task {
            await prior?.value
            try? await api.post("/movies/progress/", ["hash": hash, "time": seconds])
        }
    }
}
