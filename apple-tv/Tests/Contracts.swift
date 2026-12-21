import Foundation

// Independent fixtures. No accounts, catalog dump, API server or Xcode signing required.
@main
enum Contracts {
    static func main() throws {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        func read<T: Decodable>(_ json: String) throws -> T {
            try decoder.decode(T.self, from: Data(json.utf8))
        }
        let feed: HomeFeed = try read(
            #"""
            {"hero":{"hash":"h","title":"Hoje","backdrop":"art"},
             "rails":{"recommended":[{"hash":"h","backdrop":"art"},{"hash":"b","backdrop":"B"}],
                      "recently_added":[{"hash":"c","backdrop":"C"}],"continue_watching":[]},
             "extra_rails":[{"id":"r","title":"From the vault","items":[]}],
             "coverage":{"overall":{"seen":1,"total":10,"pct":10}}}
            """#)
        let libraries: Libraries = try read(
            #"""
            {"libraries":[
              {"hash":"tv","name":"TV Show","count":2,"items":[{"hash":"a"},{"hash":"m","type":"media","backdrop":"X","preview_episode":{"hash":"p","media":"video"}}]},
              {"hash":"empty","name":"Empty","count":0,"items":[]},
              {"hash":"edu","name":"Courses","count":1,"items":[{"hash":"d"}]}
            ]}
            """#)
        let programme = Programme(feed: feed, libraries: libraries.libraries)
        precondition(programme.premiere.map(\.id) == ["h", "m", "d", "b", "c"])
        precondition(programme.mix.map(\.id) == ["h", "m", "b"])
        precondition(programme.premiere[1].isSeries && programme.premiere[1].clip == "video")
        precondition(programme.channels.count == 2)
        precondition(feed.extraRails?.first?.title.translated == "Do fundo do acervo")
        precondition(feed.coverage?.overall.seen == 1)
        let episodes: Page<Title> = try read(#"[{"hash":"e","progress":25,"current_time":42}]"#)
        let film: Title = try read(
            #"{"hash":"f","progress":{"time":83.5},"video":"asset","tmdb_rating":7.4}"#)
        precondition(episodes.results.first?.asEpisode().endpoint == "episodes")
        precondition(episodes.results.first?.elapsed == 42)
        precondition(film.elapsed == 83.5 && film.clip == "asset")
        let finale: Title = try read(
            #"""
            {"hash":"s1e8","number":8,"season":{"number":1},"next_episode":{
                "hash":"s2e1","title":"O recomeço","number":1,"season_number":2,"cover":"art"
            }}
            """#)
        let next = finale.asEpisode().successor
        precondition(next?.hash == "s2e1" && next?.seasonNumber == 2 && next?.number == 1)
        precondition(next?.title == "O recomeço" && next?.cover == "art")
        let loop: Title = try read(#"{"type":"episode","hash":"a","next_episode":{"hash":"a"}}"#)
        let end: Title = try read(#"{"type":"episode","hash":"b","next_episode":null}"#)
        precondition(loop.successor == nil && end.successor == nil)
        precondition(film.successor == nil && finale.successor == nil)
        let prompt = EpisodePrompt(next, time: 80, duration: 100)
        precondition(prompt != nil && prompt?.countdown == nil)
        precondition(EpisodePrompt(next, time: 90, duration: 100)?.countdown == 10)
        precondition(EpisodePrompt(next, time: 99.9, duration: 100)?.countdown == 1)
        precondition(EpisodePrompt(next, time: 79.9, duration: 100) == nil)
        precondition(EpisodePrompt(next, time: 100, duration: 100) == nil)
        precondition(EpisodePrompt(next, time: 5, duration: .nan) == nil)
        precondition(EpisodePrompt(nil, time: 98, duration: 100) == nil)
        let page: Page<Title> = try read(#"{"results":[],"total_pages":3,"page":2}"#)
        let last: Page<Title> = try read(#"{"results":[],"next":null}"#)
        precondition(page.hasMore && !last.hasMore)
        let captions = Caption.parse(
            "WEBVTT\r\n\r\n1\r\n00:00:03.100 --> 00:00:05.300 align:center\r\n<i>Olá</i>\r\n日本語\r\n\r\n00:06,200 --> 00:07,300\r\nA &amp; B"
        )
        precondition(Caption.active(captions, at: 3.1) == "Olá\n日本語")
        precondition(Caption.active(captions, at: 5.3) == "")
        precondition(Caption.active(captions, at: 7.1) == "A & B")
        precondition(Caption.parse("no time codes").isEmpty)
        print("JohnFLIX tvOS · catálogo, destaques, paginação, progresso, próximo episódio e legendas OK")
    }
}
