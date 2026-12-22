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
        #expect(m.session == nil && m.apps == nil && keychain.load() == SavedAccounts() && m.suggestedAddress == store.origin)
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

    /// Two people at one store; the identity provider signs in whoever `person` names.
    private func twoPeople(_ person: @escaping () -> String) {
        StubProtocol.reset { r in
            let token = r.value(forHTTPHeaderField: "Authorization")?.replacingOccurrences(of: "Bearer ", with: "")
            return switch r.url!.path {
            case "/auth/app/token": .init(body: #"{"token":"\#(person())","expires_at":"2027-01-20T10:00:00Z","admin_expires_at":null}"#)
            case "/auth/app/logout": .init(status: 204, body: "")
            case "/api/me": .init(body: token!.hasPrefix("admin") ? #"{"id":1,"email":"","name":"Admin","is_admin":true}"# : #"{"id":7,"email":"","name":"Alice","is_admin":false}"#)
            case let p where p.hasPrefix("/api/admin"): .init(status: 403, body: #"{"detail":"admin sign-in expired"}"#)
            default: Self.answer(r)
            }
        }
    }

    @Test func switchingBetweenAccounts() async throws {
        var person = "alice"
        twoPeople { person }
        let m = model()
        try await m.signIn(address: "store.example.com", privately: false, authenticate: approve)
        await m.refresh()
        person = "admin"
        try await m.signIn(address: "store.example.com", privately: true, authenticate: approve)
        #expect(m.accounts.map(\.me.name) == ["Alice", "Admin"] && m.me?.name == "Admin")
        #expect(m.apps == nil)  // nothing of Alice's is left on screen

        m.switchTo(m.accounts[0])
        #expect(m.me?.name == "Alice" && model().me?.name == "Alice" && model().accounts.count == 2)
        #expect(!StubProtocol.requests.contains { $0.url?.path == "/auth/app/logout" })

        // signing out never continues as someone else by itself
        await m.signOut()
        #expect(m.session == nil && m.accounts.map(\.me.name) == ["Admin"] && model().session == nil)
        m.switchTo(m.accounts[0])
        #expect(m.me?.name == "Admin")
    }

    @Test func signingInAgainReplacesTheAccount() async throws {
        var person = "alice"
        twoPeople { person }
        let m = model()
        try await m.signIn(address: "store.example.com", privately: false, authenticate: approve)
        person = "alice-2"
        try await m.signIn(address: "store.example.com", privately: false, authenticate: approve)
        #expect(m.accounts.map(\.token) == ["alice-2"])
        try await Task.sleep(for: .milliseconds(100))
        #expect(StubProtocol.requests.last?.value(forHTTPHeaderField: "Authorization") == "Bearer alice")  // the old token ends
    }

    @Test func renewingAsSomeoneElseChangesNothing() async throws {
        var person = "admin"
        twoPeople { person }
        let m = model()
        try await m.signIn(address: "store.example.com", privately: false, authenticate: approve)
        await m.refresh()
        #expect(m.admin.locked)
        person = "alice"  // Safari is signed in as Alice
        await #expect(throws: APIError.self) { try await m.renewSignIn(authenticate: approve) }
        #expect(m.session?.token == "admin" && m.accounts.count == 1 && m.admin.locked)
        // the next try leaves Safari out of it
        person = "admin-2"
        var asked: Bool?
        try await m.renewSignIn { url, privately in asked = privately; return try await approve(url, privately) }
        #expect(asked == true && m.session?.token == "admin-2" && !m.admin.locked)
    }

    @Test func anEndedSessionLeavesTheOthersAlone() async throws {
        var person = "alice"
        twoPeople { person }
        let m = model()
        try await m.signIn(address: "store.example.com", privately: false, authenticate: approve)
        person = "admin"
        try await m.signIn(address: "store.example.com", privately: true, authenticate: approve)
        StubProtocol.reset { _ in .init(status: 401, body: #"{"detail":"not authenticated"}"#) }
        await m.refresh()
        #expect(m.session == nil && m.accounts.map(\.me.name) == ["Alice"] && m.signedOutReason?.contains("Admin") == true)
    }

    @Test func accountsAreEasyToTellApart() {
        func hue(_ id: Int) -> Double { Avatar.hue(SavedSession(store: store, token: "", me: Me(id: id, email: "", name: "", isAdmin: false))) }
        for id in 1..<20 {
            let d = abs(hue(id) - hue(id + 1))
            #expect(min(d, 1 - d) > 0.3 && hue(id) == hue(id))
        }
    }

    @Test func theSingleAccountOfOlderVersionsIsKept() throws {
        struct Old: Encodable { let store: StoreAddress; let token: String; let me: Me }
        let old = Old(store: store, token: "t", me: Me(id: 7, email: "", name: "Alice", isAdmin: false))
        let saved = Keychain.decode(try JSONEncoder().encode(old))
        #expect(saved.accounts.map(\.token) == ["t"] && saved.active == saved.accounts[0].id)
    }

    @Test func withAppSyncTheDeviceIsAskedAndNothingIsMarkedByHand() async throws {
        let device = #"{"id":2,"udid":"u","name":"","model":"iPhone18,1","os_version":"","ios_version":null,"status":"approved","user_id":7,"created_at":"2026-12-21T10:00:00Z","app_sync":{"last_sync_at":"2026-12-21T10:00:00Z"}}"#
        // a version the store doesn't know, read from the device
        let record = #"{"app_id":4,"version_id":null,"version":"0.9","build_version":"3","signed_at":null,"installed_at":"2026-12-21T10:00:00Z"}"#
        StubProtocol.reset { r in
            switch r.url!.path {
            case "/api/devices/mine": .init(body: "[\(device)]")
            case "/api/installs": .init(body: "[\(record)]")
            case "/api/devices/2/sync": .init(status: 202)
            default: Self.answer(r)
            }
        }
        let m = model()
        try await m.signIn(address: "store.example.com", privately: false, authenticate: approve)
        await m.refresh()
        #expect(m.isSynced && m.status(of: app(id: 4)) == .update(from: "0.9"))
        try await Task.sleep(for: .milliseconds(200))
        #expect(StubProtocol.requests.contains { $0.url?.path == "/api/devices/2/sync" && $0.httpMethod == "POST" })
    }

    @Test func aReinstallStartsSignedOut() async throws {
        StubProtocol.reset { Self.answer($0) }
        try await model().signIn(address: "store.example.com", privately: false, authenticate: approve)
        defaults.removePersistentDomain(forName: "app.ipa-store.tests")  // deleting the app clears these, not the Keychain
        #expect(model().session == nil && keychain.load() == SavedAccounts())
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
        #expect(m.session == nil && keychain.load() == SavedAccounts() && m.signedOutReason != nil)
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
