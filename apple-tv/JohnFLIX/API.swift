import Foundation
import Security

struct Credentials: Codable {
    let access: String
    let refresh: String
}

struct Service: Equatable, Sendable {
    let rawValue: String

    static let local = Service(rawValue: "http://127.0.0.1:8126")
    static var initial: Service {
        if let saved = UserDefaults.standard.string(forKey: "service"), let server = verified(saved) { return server }
        #if DEBUG && targetEnvironment(simulator)
        return .local
        #else
        return Service(rawValue: "")
        #endif
    }
    static func verified(_ input: String) -> Service? {
        let raw = input.trimmingCharacters(in: .whitespacesAndNewlines)
        #if DEBUG && targetEnvironment(simulator)
        if raw == local.rawValue { return .local }
        #endif
        guard let url = URLComponents(string: raw), url.scheme == "https",
              let host = url.host, !host.isEmpty, url.user == nil, url.password == nil,
              url.query == nil, url.fragment == nil, ["", "/"].contains(url.path) else { return nil }
        return Service(rawValue: raw.hasSuffix("/") ? String(raw.dropLast()) : raw)
    }
}

enum APIError: LocalizedError {
    case expired, invalid
    case server(Int)
    case decoding, keychain, unavailable
    var errorDescription: String? {
        switch self {
        case .expired: return "Sua sessão expirou. Entre de novo."
        case .invalid: return "Confira seu usuário e sua senha."
        case .server(let code): return "O JohnFLIX respondeu com o código \(code)."
        case .decoding: return "A resposta do catálogo não pôde ser lida."
        case .keychain: return "Não foi possível guardar a sessão nesta Apple TV."
        case .unavailable: return "Este vídeo não está disponível."
        }
    }
}

private enum Keychain {
    static func query(_ service: Service) -> [String: Any] {
        [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: "br.dev.john.flix.tv",
            kSecAttrAccount as String: service.rawValue,
        ]
    }
    static func load(_ service: Service) -> Credentials? {
        var q = query(service)
        q[kSecReturnData as String] = true
        var value: CFTypeRef?
        guard SecItemCopyMatching(q as CFDictionary, &value) == errSecSuccess,
            let data = value as? Data
        else { return nil }
        return try? JSONDecoder().decode(Credentials.self, from: data)
    }
    static func set(_ session: Credentials?, service: Service) throws {
        let q = query(service)
        guard let session else {
            let status = SecItemDelete(q as CFDictionary)
            guard status == errSecSuccess || status == errSecItemNotFound else { throw APIError.keychain }
            return
        }
        let attributes: [String: Any] = [
            kSecValueData as String: try JSONEncoder().encode(session),
            kSecAttrAccessible as String: kSecAttrAccessibleWhenUnlockedThisDeviceOnly,
        ]
        let status = SecItemUpdate(q as CFDictionary, attributes as CFDictionary)
        if status == errSecItemNotFound {
            guard SecItemAdd(q.merging(attributes) { _, new in new } as CFDictionary, nil) == errSecSuccess
            else { throw APIError.keychain }
        } else if status != errSecSuccess {
            throw APIError.keychain
        }
    }
}

actor API {
    let service: Service
    private var credentials: Credentials?
    private var refreshTask: Task<Credentials, Error>?
    private let transport: URLSession = {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.timeoutIntervalForRequest = 24
        return URLSession(configuration: configuration)
    }()
    init(_ service: Service) {
        self.service = service
        credentials = Keychain.load(service)
    }
    func restore() throws -> Bool {
        #if DEBUG && targetEnvironment(simulator)
            // Optional single-use fixture from the isolated Django development server.
            if service == .local, let json = ProcessInfo.processInfo.environment["JF_LOCAL_SESSION"] {
                let session = try JSONDecoder().decode(Credentials.self, from: Data(json.utf8))
                try save(session)
            }
        #endif
        return credentials != nil
    }
    private func save(_ session: Credentials?) throws {
        try Keychain.set(session, service: service)
        credentials = session
    }
    func logout() throws {
        refreshTask?.cancel()
        refreshTask = nil
        try save(nil)
    }

    private func send(
        _ path: String, _ query: [String: String], _ body: [String: Any]?,
        access: String? = nil
    ) async throws -> (Data, Int) {
        guard var url = URLComponents(string: service.rawValue), path.hasPrefix("/") else {
            throw URLError(.badURL)
        }
        url.path = path
        if !query.isEmpty { url.queryItems = query.map { URLQueryItem(name: $0.key, value: $0.value) } }
        guard let target = url.url else { throw URLError(.badURL) }
        var request = URLRequest(url: target)
        if let access { request.setValue("Bearer " + access, forHTTPHeaderField: "Authorization") }
        if let body {
            request.httpMethod = "POST"
            request.httpBody = try JSONSerialization.data(withJSONObject: body)
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        let (data, response) = try await transport.data(for: request)
        guard let http = response as? HTTPURLResponse else { throw URLError(.badServerResponse) }
        return (data, http.statusCode)
    }
    func login(username: String, password: String) async throws {
        let (data, code) = try await send("/auth/login/", [:], ["username": username, "password": password])
        guard (200..<300).contains(code) else {
            throw [400, 401, 403].contains(code) ? APIError.invalid : APIError.server(code)
        }
        try save(JSONDecoder().decode(Credentials.self, from: data))
    }
    private func refresh(_ old: Credentials) async throws -> Credentials {
        if let task = refreshTask { return try await task.value }
        let task = Task<Credentials, Error> {
            struct Refresh: Decodable {
                let access: String
                let refresh: String?
            }
            let (data, code) = try await send("/auth/refresh/", [:], ["refresh": old.refresh])
            try Task.checkCancellation()
            if code == 401 || code == 400 {
                try save(nil)
                throw APIError.expired
            }
            guard code == 200 else { throw APIError.server(code) }
            let new = try JSONDecoder().decode(Refresh.self, from: data)
            let session = Credentials(access: new.access, refresh: new.refresh ?? old.refresh)
            try save(session)
            return session
        }
        refreshTask = task
        defer { refreshTask = nil }
        return try await task.value
    }
    private func data(_ path: String, _ query: [String: String], _ body: [String: Any]?) async throws -> Data
    {
        guard let old = credentials else { throw APIError.expired }
        var (result, code) = try await send(path, query, body, access: old.access)
        if code == 401 {
            guard let current = credentials else { throw APIError.expired }
            let next = current.access == old.access ? try await refresh(old) : current
            (result, code) = try await send(path, query, body, access: next.access)
        }
        guard (200..<300).contains(code) else { throw APIError.server(code) }
        return result
    }
    func get<T: Decodable>(
        _ path: String, _ query: [String: String] = [:],
        body: [String: Any]? = nil
    ) async throws -> T {
        let result = try await data(path, query, body)
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        do { return try decoder.decode(T.self, from: result) } catch {
            #if DEBUG
                print("Decoding \(T.self): \(error)")
            #endif
            throw APIError.decoding
        }
    }
    func post(_ path: String, _ body: [String: Any]) async throws {
        _ = try await data(path, [:], body)
    }
    func playable(_ hash: String, episode: Bool) async throws -> Title {
        let title: Title = try await get("/\(episode ? "episodes" : "movies")/\(hash)/")
        guard title.id == hash, let source = title.clip, URL(string: source)?.scheme != nil else {
            throw APIError.unavailable
        }
        return episode ? title.asEpisode() : title
    }
    func programme() async throws -> Programme {
        async let feed: HomeFeed = get("/home/feed/")
        async let libraries: Libraries = get("/discovery/libraries/")
        return try await Programme(feed: feed, libraries: libraries.libraries)
    }
}
