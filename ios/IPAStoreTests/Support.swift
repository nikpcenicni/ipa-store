import Foundation
@testable import IPAStore

/// Answers requests from a closure and records them, so tests see exactly what would go over the network.
final class StubProtocol: URLProtocol, @unchecked Sendable {
    struct Answer { var status = 200; var body = "{}"; var headers: [String: String] = [:] }
    nonisolated(unsafe) static var handler: (URLRequest) -> Answer = { _ in Answer() }
    nonisolated(unsafe) static var requests: [URLRequest] = []

    static func session() -> URLSession {
        let c = URLSessionConfiguration.ephemeral
        c.protocolClasses = [StubProtocol.self]
        return APIClient.makeSession(c)
    }

    static func reset(_ handler: @escaping (URLRequest) -> Answer) { requests = []; self.handler = handler }

    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func stopLoading() {}
    override func startLoading() {
        Self.requests.append(request)
        let a = Self.handler(request)
        let response = HTTPURLResponse(url: request.url!, statusCode: a.status, httpVersion: nil, headerFields: a.headers)!
        if let target = a.headers["Location"].flatMap({ URL(string: $0) }) {
            client?.urlProtocol(self, wasRedirectedTo: URLRequest(url: target), redirectResponse: response)
            // when the client refuses to follow, the redirect itself is the answer
        }
        client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: Data(a.body.utf8))
        client?.urlProtocolDidFinishLoading(self)
    }
}

func date(_ s: String) -> Date { try! Date(s, strategy: .iso8601) }

func version(_ v: String, build: String? = "1", id: Int = 1, status: VersionStatus = .published, signed: String? = "2026-12-01T00:00:00Z",
             signedAs: String? = nil) -> AppVersion {
    AppVersion(id: id, appId: 1, version: v, buildVersion: build, status: status, size: nil, createdAt: nil, signedAt: signed.map(date),
               releasedAt: nil, error: nil, notes: nil, signedBundleId: signedAs)
}

func app(_ name: String = "Demo", id: Int = 1, bundle: String = "com.example.demo", category: IPAStore.Category? = nil, rating: Double? = nil,
         live: AppVersion? = version("1.0")) -> StoreApp {
    StoreApp(id: id, bundleId: bundle, name: name, developer: "Dev", iconUrl: nil, description: nil, replacesApp: nil, category: category,
             rating: RatingSummary(average: rating, count: rating == nil ? 0 : 1, histogram: [:]), publishedVersion: live)
}
