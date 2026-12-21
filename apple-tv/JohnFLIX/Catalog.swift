import Foundation

struct MediaRef: Decodable, Equatable {
    let hash: String
    let duration: Double?
    let media: String?
    let title: String?
    let cover: String?
    let seasonNumber: Int?
    let number: Int?
}

struct Title: Identifiable, Hashable, Decodable {
    struct Genre: Decodable { let name: String }
    struct Progress: Decodable {
        let time: Double?
        let percentage: Double?
        private enum Keys: CodingKey { case time }
        init(from decoder: Decoder) throws {
            if let number = try? decoder.singleValueContainer().decode(Double.self) {
                percentage = number
                time = nil
            } else {
                percentage = nil
                time = try decoder.container(keyedBy: Keys.self).decodeIfPresent(Double.self, forKey: .time)
            }
        }
    }
    let hash: String
    var type: String?
    let title: String?
    let name: String?
    let library: String?
    let series: String?
    let cover: String?
    let backdrop: String?
    let date: String?
    let genre: [Genre]?
    let duration: Double?
    let number: Int?
    let tmdbRating: Double?
    let tagline: String?
    let reason: String?
    let description: String?
    let isWatchlist: Bool?
    let rating: Int?
    let favorite: Bool?
    let progress: Progress?
    let currentTime: Double?
    let subtitle: CaptionTrack?
    var elapsed: Double { progress?.time ?? currentTime ?? 0 }
    let video: String?
    let media: String?
    let previewEpisode: MediaRef?
    let nextEpisode: MediaRef?
    let affinity: Double?
    let connections: [String]?

    var id: String { hash }
    var isSeries: Bool { type == "media" || type == "series" || previewEpisode != nil }
    var isEpisode: Bool { type == "episode" }
    // The server resolves season boundaries, gaps and visibility for this account.
    var successor: MediaRef? {
        guard isEpisode, let nextEpisode, !nextEpisode.hash.isEmpty, nextEpisode.hash != id else {
            return nil
        }
        return nextEpisode
    }
    var endpoint: String { isSeries ? "media" : isEpisode ? "episodes" : "movies" }
    var display: String { title?.nonempty ?? name?.nonempty ?? series ?? "Episódio \(number ?? 1)" }
    var image: String? { backdrop?.nonempty ?? cover }
    var clip: String? { video?.nonempty ?? previewEpisode?.media ?? media }
    var text: String { tagline?.nonempty ?? description ?? "" }
    var info: [String] {
        [
            date.map { String($0.prefix(4)) }, genre?.first?.name.translated,
            duration.map { $0.runtime }, tmdbRating.map { $0 > 0 ? String(format: "★ %.1f", $0) : "" },
        ]
        .compactMap { $0?.nonempty }
    }
    func asEpisode() -> Self {
        var value = self
        value.type = "episode"
        return value
    }
    static func == (lhs: Self, rhs: Self) -> Bool { lhs.id == rhs.id }
    func hash(into hasher: inout Hasher) { hasher.combine(id) }
}

struct EpisodePrompt: Equatable {
    let episode: MediaRef
    let countdown: Int?

    // Use the media clock so pausing, buffering and seeking also control the prompt.
    init?(_ episode: MediaRef?, time: Double, duration: Double) {
        guard let episode, time.isFinite, time >= 0, duration.isFinite, duration > 0 else { return nil }
        let remaining = ceil(duration - time)
        guard remaining <= 20, remaining > 0 else { return nil }
        self.episode = episode
        countdown = remaining <= 10 ? Int(remaining) : nil
    }
}

struct Library: Decodable, Identifiable, Hashable {
    let hash: String
    let name: String
    let cover: String?
    let count: Int
    let items: [Title]
    var id: String { hash }
    var highlight: Title? { items.first(where: { $0.backdrop != nil }) ?? items.first }
}

struct Playlist: Decodable, Identifiable {
    let hash: String
    let name: String
    let movies: [Title]?
    let series: [Title]?
    var id: String { hash }
    var items: [Title] {
        (movies ?? [])
            + (series ?? []).map {
                var show = $0
                show.type = "media"
                return show
            }
    }
}

struct HomeFeed: Decodable {
    struct Rails: Decodable {
        let recommended: [Title]
        let recentlyAdded: [Title]
        let continueWatching: [Title]
        let playlists: [Playlist]?
    }
    let hero: Title?
    let rails: Rails
    let extraRails: [Group]?
    let coverage: Coverage?
    struct Coverage: Decodable {
        struct Overall: Decodable {
            let seen: Int
            let total: Int
            let pct: Double
        }
        let overall: Overall
    }
}

struct Programme {
    let feed: HomeFeed
    let libraries: [Library]
    var channels: [Library] { libraries.filter { !$0.items.isEmpty } }
    var films: [Title] {
        let candidates = [feed.hero].compactMap { $0 } + feed.rails.recommended + feed.rails.recentlyAdded
        return Array(candidates.filter { $0.backdrop != nil }.unique.prefix(5))
    }
    // Match Home.tsx + Marquee.tsx, including the fallback when a library has no art.
    var premiere: [Title] {
        var choices = [films.first ?? feed.hero].compactMap { $0 }
        choices += channels.compactMap(\.highlight).prefix(3)
        choices += films.dropFirst()
        choices += feed.rails.recentlyAdded + feed.rails.recommended + feed.rails.continueWatching
        return Array(choices.unique.prefix(5))
    }
    var mix: [Title] {
        (0..<4).flatMap { i in
            [feed.rails.recommended[safe: i]].compactMap { $0 }
                + channels.compactMap { $0.items[safe: i + 1] }
        }.unique
    }
}

struct Libraries: Decodable { let libraries: [Library] }
struct Network: Decodable {
    let center: Title
    let neighbors: [Title]
}
struct Surprise: Decodable { let pick: Title? }
struct SessionPicks: Decodable {
    let items: [Title]
    let more: Bool?
}
struct Group: Decodable, Identifiable {
    let id: String
    let title: String
    let items: [Title]
    let total: Int?
}
struct Season: Decodable, Identifiable {
    let number: Int
    let name: String?
    let hidden: Bool?
    var id: Int { number }
}
struct Saved: Decodable { let inWatchlist: Bool }
struct Preference: Decodable {
    let rating: Int
    let favorite: Bool
}

struct Page<T: Decodable>: Decodable {
    let results: [T]
    let next: String?
    let hasNext: Bool?
    var hasMore: Bool { hasNext ?? (next != nil) }

    private enum CodingKeys: CodingKey { case results, next, hasNext, page, totalPages }
    init(from decoder: Decoder) throws {
        if let list = try? decoder.singleValueContainer().decode([T].self) {
            results = list
            next = nil
            hasNext = false
        } else {
            let c = try decoder.container(keyedBy: CodingKeys.self)
            results = try c.decode([T].self, forKey: .results)
            next = try? c.decode(String.self, forKey: .next)
            if let flag = try? c.decode(Bool.self, forKey: .hasNext) {
                hasNext = flag
            } else if let page = try? c.decode(Int.self, forKey: .page),
                let pages = try? c.decode(Int.self, forKey: .totalPages)
            {
                hasNext = page < pages
            } else {
                hasNext = nil
            }
        }
    }
}

extension Array {
    subscript(safe i: Int) -> Element? { indices.contains(i) ? self[i] : nil }
}
extension Array where Element == Title {
    var unique: [Title] {
        var seen = Set<String>()
        return filter { seen.insert($0.id).inserted }
    }
}
extension Double {
    var runtime: String {
        guard self > 0, isFinite, self < 1e10 else { return "" }
        let m = Int(ceil(self / 60))
        if m < 60 { return "\(m) min" }
        return "\(m/60)h" + (m % 60 > 0 ? " \(m%60)min" : "")
    }
}
extension String {
    var nonempty: String? { isEmpty ? nil : self }
    var translated: String {
        if let value = CatalogLabels.lookup[self] { return value }
        for (prefix, pt) in [
            ("Tonight: ", "Hoje tem "), ("Collection: ", ""), ("Tonight's genre: ", "Gênero da noite · "),
        ] where hasPrefix(prefix) {
            return pt + String(dropFirst(prefix.count)).translated
        }
        return self
    }
}
