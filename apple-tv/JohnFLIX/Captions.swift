import Foundation

struct CaptionTrack: Decodable {
    let url: String?
    let label: String?
    let timeOffset: Double?
}

struct Caption: Equatable {
    let start: Double
    let end: Double
    let text: String

    private static func time(_ stamp: Substring) -> Double? {
        let parts = stamp.replacingOccurrences(of: ",", with: ".").split(separator: ":")
        guard (2...3).contains(parts.count), let seconds = Double(parts.last!),
            let minutes = Double(parts[parts.count - 2]),
            let hours = Double(parts.count == 3 ? String(parts[0]) : "0")
        else { return nil }
        return hours * 3600 + minutes * 60 + seconds
    }
    static func parse(_ data: String) -> [Caption] {
        data.replacingOccurrences(of: "\r\n", with: "\n").components(separatedBy: "\n\n").compactMap {
            block in
            let lines = block.split(separator: "\n")
            guard let marker = lines.firstIndex(where: { $0.contains("-->") }) else { return nil }
            let stamps = lines[marker].split(whereSeparator: \.isWhitespace)
            guard stamps.count >= 3, stamps[1] == "-->", let start = time(stamps[0]),
                let end = time(stamps[2]), end > start
            else { return nil }
            let text = lines.dropFirst(marker + 1).joined(separator: "\n")
                .replacingOccurrences(of: "<[^>]*>", with: "", options: .regularExpression)
                .replacingOccurrences(of: "&lt;", with: "<").replacingOccurrences(of: "&gt;", with: ">")
                .replacingOccurrences(of: "&amp;", with: "&")
            return text.isEmpty ? nil : Caption(start: start, end: end, text: text)
        }.sorted { $0.start < $1.start }
    }
    static func active(_ list: [Caption], at time: Double) -> String {
        var a = 0
        var b = list.count
        while a < b {
            let mid = (a + b) / 2
            if list[mid].start <= time { a = mid + 1 } else { b = mid }
        }
        return a > 0 && time < list[a - 1].end ? list[a - 1].text : ""
    }
}
