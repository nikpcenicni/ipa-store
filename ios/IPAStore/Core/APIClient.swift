import Foundation

enum APIError: LocalizedError, Equatable {
    case http(status: Int, detail: String?)
    case notAuthenticated
    case adminSignInExpired
    case offline(String)
    case badResponse

    var errorDescription: String? {
        switch self {
        case .http(429, _): "Too many requests. Wait a minute and try again."
        case .http(let status, let detail):
            detail.map { $0.prefix(1).uppercased() + $0.dropFirst() } ?? "The store answered with an error (\(status))."
        case .notAuthenticated: "Your sign-in has ended. Sign in again."
        case .adminSignInExpired: "Sign in again to manage the store."
        case .offline(let message): message
        case .badResponse: "The store sent an answer this app doesn’t understand. The app or the store may need an update."
        }
    }
}

/// JSON for request bodies, including an explicit `null` (which clears a field in PATCH requests).
enum JSONValue: Encodable, Sendable, Equatable, ExpressibleByStringLiteral, ExpressibleByBooleanLiteral, ExpressibleByIntegerLiteral {
    case string(String), int(Int), bool(Bool), null

    init(stringLiteral value: String) { self = .string(value) }
    init(booleanLiteral value: Bool) { self = .bool(value) }
    init(integerLiteral value: Int) { self = .int(value) }
    /// A trimmed string, or null when nothing is left.
    init(orNull text: String?) {
        let t = text?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        self = t.isEmpty ? .null : .string(t)
    }

    func encode(to encoder: Encoder) throws {
        var c = encoder.singleValueContainer()
        switch self {
        case .string(let v): try c.encode(v)
        case .int(let v): try c.encode(v)
        case .bool(let v): try c.encode(v)
        case .null: try c.encodeNil()
        }
    }
}

struct APIClient: Sendable {
    let store: StoreAddress
    let token: String?
    private let session: URLSession

    init(store: StoreAddress, token: String? = nil, session: URLSession = APIClient.makeSession()) {
        self.store = store
        self.token = token
        self.session = session
    }

    static func makeSession(_ config: URLSessionConfiguration = .default) -> URLSession {
        config.httpShouldSetCookies = false
        config.httpCookieStorage = nil
        config.urlCache = nil
        config.timeoutIntervalForRequest = 30
        return URLSession(configuration: config)
    }

    static let decoder: JSONDecoder = {
        let d = JSONDecoder()
        d.keyDecodingStrategy = .convertFromSnakeCase
        d.dateDecodingStrategy = .iso8601
        return d
    }()

    // MARK: Requests

    func get<T: Decodable>(_ path: String, query: [String: String] = [:]) async throws -> T {
        try decode(await send(request("GET", path, query: query)))
    }

    func send<T: Decodable>(_ method: String, _ path: String, body: [String: JSONValue]? = nil, timeout: TimeInterval = 30) async throws -> T {
        try decode(await send(request(method, path, body: body, timeout: timeout)))
    }

    func perform(_ method: String, _ path: String, body: [String: JSONValue]? = nil) async throws {
        _ = try await send(request(method, path, body: body))
    }

    func data(_ path: String) async throws -> Data { try await send(request("GET", path)) }

    /// Uploads a file as the `file` part of a multipart form, streamed from disk because an IPA can be gigabytes.
    func upload<T: Decodable>(_ path: String, file: URL) async throws -> T {
        let boundary = "ipa-store-\(UUID().uuidString)"
        let body = try await Task.detached { try Multipart.write(file: file, boundary: boundary) }.value
        defer { try? FileManager.default.removeItem(at: body) }
        var r = try request("POST", path, timeout: 3600)
        r.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")
        return try decode(await check { try await session.upload(for: r, fromFile: body, delegate: SameOrigin(store: store)) })
    }

    func request(_ method: String, _ path: String, query: [String: String] = [:], body: [String: JSONValue]? = nil,
                 timeout: TimeInterval = 30) throws -> URLRequest {
        guard var c = URLComponents(string: store.origin + path) else { throw APIError.badResponse }
        if !query.isEmpty {
            c.queryItems = query.sorted { $0.key < $1.key }.map { URLQueryItem(name: $0.key, value: $0.value) }
            // URLComponents leaves "+" alone, which servers read as a space
            c.percentEncodedQuery = c.percentEncodedQuery?.replacingOccurrences(of: "+", with: "%2B")
        }
        // the path may come from the store's answers (icon_url): never send the token anywhere else
        guard let url = c.url, store.contains(url) else { throw APIError.badResponse }
        var r = URLRequest(url: url, timeoutInterval: timeout)
        r.httpMethod = method
        r.setValue("ipa-store", forHTTPHeaderField: "X-Requested-With")
        if let token { r.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization") }
        if let body {
            r.httpBody = try JSONEncoder().encode(body)
            r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        return r
    }

    private func send(_ r: URLRequest) async throws -> Data {
        try await check { try await session.data(for: r, delegate: SameOrigin(store: store)) }
    }

    private func check(_ load: () async throws -> (Data, URLResponse)) async throws -> Data {
        let data: Data, response: URLResponse
        do { (data, response) = try await load() } catch let e as URLError {
            if e.code == .cancelled { throw CancellationError() }
            throw APIError.offline(e.localizedDescription)
        }
        guard let http = response as? HTTPURLResponse else { throw APIError.badResponse }
        guard !(200..<300).contains(http.statusCode) else { return data }
        let detail = (try? JSONDecoder().decode([String: String].self, from: data))?["detail"]
        switch (http.statusCode, detail) {
        case (401, _): throw APIError.notAuthenticated
        case (403, "admin sign-in expired"): throw APIError.adminSignInExpired
        default: throw APIError.http(status: http.statusCode, detail: detail)
        }
    }

    private func decode<T: Decodable>(_ data: Data) throws -> T {
        do { return try Self.decoder.decode(T.self, from: data) } catch { throw APIError.badResponse }
    }
}

/// Refuses redirects that leave the store, so the bearer token never does.
private final class SameOrigin: NSObject, URLSessionTaskDelegate, Sendable {
    let store: StoreAddress
    init(store: StoreAddress) { self.store = store }

    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest) async -> URLRequest? {
        request.url.map(store.contains) == true ? request : nil
    }
}

enum Multipart {
    /// Writes the multipart body for one file to a temporary file, a chunk at a time.
    static func write(file: URL, boundary: String) throws -> URL {
        let name = file.lastPathComponent.filter { !"\"\\\r\n".contains($0) }
        let out = FileManager.default.temporaryDirectory.appending(path: "\(UUID().uuidString).upload")
        guard FileManager.default.createFile(atPath: out.path, contents: nil) else { throw CocoaError(.fileWriteUnknown) }
        do {
            let input = try FileHandle(forReadingFrom: file), output = try FileHandle(forWritingTo: out)
            defer { try? input.close(); try? output.close() }
            try output.write(contentsOf: Data(("--\(boundary)\r\nContent-Disposition: form-data; name=\"file\"; filename=\"\(name)\"\r\n"
                + "Content-Type: application/octet-stream\r\n\r\n").utf8))
            while let chunk = try input.read(upToCount: 1 << 20), !chunk.isEmpty { try output.write(contentsOf: chunk) }
            try output.write(contentsOf: Data("\r\n--\(boundary)--\r\n".utf8))
        } catch {
            try? FileManager.default.removeItem(at: out)
            throw error
        }
        return out
    }
}
