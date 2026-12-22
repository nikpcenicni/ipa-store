import Foundation
import Testing
@testable import IPAStore

/// These share the stubbed network, so they run one at a time.
@Suite(.serialized) @MainActor
struct ModelTests {
    let store = StoreAddress("https://store.example.com")!
    let keychain = Keychain(service: "app.ipa-store.tests")
    let defaults: UserDefaults

    init() {
        let suite = "app.ipa-store.tests"
        defaults = UserDefaults(suiteName: suite)!
        defaults.removePersistentDomain(forName: suite)
        keychain.clear()
    }

    func client(_ token: String? = "secret") -> APIClient { APIClient(store: store, token: token, session: StubProtocol.session()) }
    func model() -> AppModel { AppModel(keychain: keychain, defaults: defaults, hardware: "iPhone18,1") { APIClient(store: $0, token: $1, session: StubProtocol.session()) } }

    static func answer(_ r: URLRequest, isAdmin: Bool = false) -> StubProtocol.Answer {
        switch r.url!.path {
        case "/auth/app/config": .init(body: #"{"login":true}"#)
        case "/auth/app/token": .init(body: #"{"token":"secret","expires_at":"2027-01-20T10:00:00Z","admin_expires_at":null}"#)
        case "/api/me": .init(body: #"{"id":7,"email":"a@example.com","name":"Alice","is_admin":\#(isAdmin)}"#)
        case "/api/apps", "/api/devices/mine", "/api/reports/mine": .init(body: "[]")
        default: .init(status: 404, body: #"{"detail":"not found"}"#)
        }
    }

    /// What the sign-in sheet does: hands back the code with the state it was given.
    func approve(_ url: URL, _: Bool) async throws -> URL {
        let state = URLComponents(url: url, resolvingAgainstBaseURL: false)!.queryItems!.first { $0.name == "state" }!.value!
        return URL(string: "ipa-store://auth?code=one-time&state=\(state)")!
    }

    @Test func signInKeepsTheSessionAndSignOutRemovesIt() async throws {
        StubProtocol.reset { Self.answer($0) }
        let m = model()
        try await m.signIn(address: "store.example.com", privately: false, authenticate: approve)
        #expect(m.me?.name == "Alice")
        #expect(model().session?.token == "secret")  // the next launch
        await m.refresh()
        #expect(m.apps == [] && m.access == .unregistered && m.loadError == nil)

        await m.signOut()
        #expect(m.session == nil && m.apps == nil && keychain.load() == nil && m.suggestedAddress == store.origin)
        let last = try #require(StubProtocol.requests.last)
        #expect(last.url?.path == "/auth/app/logout" && last.value(forHTTPHeaderField: "Authorization") == "Bearer secret")
    }

    @Test func installsComeFromTheStoreForThisDevice() async throws {
        let device = { (id: Int, model: String) in
            #"{"id":\#(id),"udid":"u","name":"","model":"\#(model)","os_version":"","ios_version":null,"status":"approved","user_id":7,"created_at":"2026-12-21T10:00:00Z"}"#
        }
        let record = #"{"app_id":4,"version_id":9,"version":"1.0","build_version":null,"signed_at":null,"installed_at":"2026-12-21T10:00:00Z"}"#
        StubProtocol.reset { r in
            switch r.url!.path {
            case "/api/devices/mine": .init(body: "[\(device(1, "iPad13,4")),\(device(2, "iPhone18,1"))]")
            case "/api/installs": .init(body: "[\(record)]")
            case "/api/installs/4": .init(body: record)
            default: Self.answer(r)
            }
        }
        let m = model()
        try await m.signIn(address: "store.example.com", privately: false, authenticate: approve)
        // what rc.1 kept on the device goes to the store first, once
        defaults.set(Data(#"{"4":{"versionId":9,"version":"1.0"}}"#.utf8), forKey: "installs.\(store.origin)")
        await m.refresh()
        #expect(m.thisDevice?.device?.id == 2 && m.installs[4]?.versionId == 9)
        let calls = StubProtocol.requests.filter { $0.url!.path.hasPrefix("/api/installs") }
        #expect(calls.map(\.httpMethod) == ["PUT", "GET"] && calls.last?.url?.query() == "device_id=2")
        #expect(defaults.data(forKey: "installs.\(store.origin)") == nil)
    }

    @Test func aReinstallStartsSignedOut() async throws {
        StubProtocol.reset { Self.answer($0) }
        try await model().signIn(address: "store.example.com", privately: false, authenticate: approve)
        defaults.removePersistentDomain(forName: "app.ipa-store.tests")  // deleting the app clears these, not the Keychain
        #expect(model().session == nil && keychain.load() == nil)
    }

    @Test func somethingElseAtTheAddressIsExplained() async {
        StubProtocol.reset { _ in .init(body: "<html>") }
        await #expect(throws: APIError.offline("other.example.com isn’t an IPA Store, or runs a version too old for this app.")) {
            try await model().signIn(address: "other.example.com", privately: false, authenticate: approve)
        }
    }

    @Test func endedSessionSignsOut() async throws {
        StubProtocol.reset { Self.answer($0) }
        let m = model()
        try await m.signIn(address: "store.example.com", privately: false, authenticate: approve)
        StubProtocol.reset { _ in .init(status: 401, body: #"{"detail":"not authenticated"}"#) }
        await m.refresh()
        #expect(m.session == nil && keychain.load() == nil && m.signedOutReason != nil)
    }

    @Test func beingOfflineDoesNotSignOut() async throws {
        StubProtocol.reset { Self.answer($0) }
        let m = model()
        try await m.signIn(address: "store.example.com", privately: false, authenticate: approve)
        StubProtocol.reset { _ in .init(status: 502, body: "bad gateway") }
        await m.refresh()
        #expect(m.session != nil && m.loadError != nil)
    }

    @Test func adminAccessEndsWithoutSigningOut() async throws {
        StubProtocol.reset { r in
            r.url!.path.hasPrefix("/api/admin") ? .init(status: 403, body: #"{"detail":"admin sign-in expired"}"#) : Self.answer(r, isAdmin: true)
        }
        let m = model()
        try await m.signIn(address: "store.example.com", privately: false, authenticate: approve)
        await m.refresh()
        #expect(m.admin.locked && m.session != nil)
        try await m.renewSignIn(authenticate: approve)
        #expect(!m.admin.locked && m.session != nil)
    }

    @Test func theTokenNeverLeavesTheStore() async throws {
        #expect(throws: APIError.badResponse) { try client().request("GET", "@evil.example/x") }
        #expect(throws: APIError.badResponse) { try client().request("GET", ".evil.example/x") }
        StubProtocol.reset { r in
            r.url!.host() == "store.example.com" ? .init(status: 302, headers: ["Location": "https://evil.example/x"]) : .init(body: "[]")
        }
        await #expect(throws: (any Error).self) { let _: [StoreApp] = try await client().get("/api/apps") }
        #expect(StubProtocol.requests.allSatisfy { $0.url?.host() == "store.example.com" })
    }

    @Test func requestsAreEncodedForTheStore() throws {
        let r = try client().request("PATCH", "/api/admin/apps/1", query: ["q": "a+b&c"], body: ["category": .null])
        #expect(r.url?.query() == "q=a%2Bb%26c")
        #expect(r.httpBody == Data(#"{"category":null}"#.utf8))
        #expect(r.value(forHTTPHeaderField: "X-Requested-With") == "ipa-store")
    }

    @Test func multipartBody() throws {
        let file = FileManager.default.temporaryDirectory.appending(path: "a\"b.ipa")
        try Data("payload".utf8).write(to: file)
        let body = try Multipart.write(file: file, boundary: "B")
        defer { try? FileManager.default.removeItem(at: body); try? FileManager.default.removeItem(at: file) }
        #expect(try String(contentsOf: body, encoding: .utf8) == "--B\r\nContent-Disposition: form-data; name=\"file\"; filename=\"ab.ipa\"\r\nContent-Type: application/octet-stream\r\n\r\npayload\r\n--B--\r\n")
    }

    @Test func tappingTheOpenTabGoesBackToItsStart() {
        let n = Navigator()
        n.open(.adminApps)
        n.select(.apps)
        n.select(.admin)
        #expect(n.path(.admin).wrappedValue == [.screen(.adminApps)])
        n.select(.admin)
        #expect(n.path(.admin).wrappedValue == [])
    }

    @Test func placeSurvivesALayoutChange() {
        let n = Navigator()
        n.adapt(regular: true)
        n.open(.adminApps)
        n.detailPath.wrappedValue = [.adminApp(3)]
        n.adapt(regular: false)
        #expect(n.tab == .admin && n.path(.admin).wrappedValue == [.screen(.adminApps), .adminApp(3)])
        n.adapt(regular: true)
        #expect(n.screen == .adminApps && n.detailPath.wrappedValue == [.adminApp(3)])
        n.adapt(regular: false)
        n.path(.admin).wrappedValue = []
        n.adapt(regular: true)
        #expect(n.screen == .adminDevices)
    }
}
