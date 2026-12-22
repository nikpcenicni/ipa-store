import Observation
import SwiftUI

/// The account and everything a user sees. Admin data lives in `admin`.
@MainActor @Observable
final class AppModel {
    struct Notice: Equatable, Identifiable {
        enum Kind { case success, error }
        let id = UUID()
        let kind: Kind
        let text: String
    }

    typealias Authenticate = (_ url: URL, _ privately: Bool) async throws -> URL

    private(set) var session: SavedSession?
    private(set) var api: APIClient?
    /// The address on the sign-in screen: the last store, a build-time default or a connect link.
    var suggestedAddress: String
    /// Why the user is back on the sign-in screen.
    var signedOutReason: String?

    private(set) var apps: [StoreApp]?
    private(set) var devices: [Device]?
    private(set) var reports: [Report]?
    private(set) var loadError: String?
    private(set) var installs: [Int: InstallRecord] = [:]
    private var chosenDevice: Int?
    @ObservationIgnored private var watching: Task<Void, Never>?
    var notice: Notice?

    let navigator = Navigator()
    let admin = AdminModel()

    private let keychain: Keychain
    private let defaults: UserDefaults
    private let hardware: String
    private let makeClient: @Sendable (StoreAddress, String?) -> APIClient
    private static let addressKey = "storeAddress"

    init(keychain: Keychain = Keychain(), defaults: UserDefaults = .standard, hardware: String = Hardware.model,
         makeClient: @escaping @Sendable (StoreAddress, String?) -> APIClient = { APIClient(store: $0, token: $1) }) {
        self.keychain = keychain
        self.defaults = defaults
        self.hardware = hardware
        self.makeClient = makeClient
        let builtIn = Bundle.main.object(forInfoDictionaryKey: "IPAStoreDefaultAddress") as? String ?? ""
        #if DEBUG
        let env = ProcessInfo.processInfo.environment
        if env["IPA_STORE_RESET"] == "1" { keychain.clear(); defaults.removePersistentDomain(forName: RunningApp.current.bundleId) }
        suggestedAddress = env["IPA_STORE_ADDRESS"] ?? defaults.string(forKey: Self.addressKey) ?? builtIn
        #else
        suggestedAddress = defaults.string(forKey: Self.addressKey) ?? builtIn
        #endif
        // The Keychain outlives the app. After a reinstall, start signed out instead of resuming an old session.
        if defaults.string(forKey: Self.addressKey) == nil { keychain.clear() }
        if let saved = keychain.load() { begin(saved) }
        admin.owner = self
    }

    var me: Me? { session?.me }
    var access: DeviceAccess? { devices.map(DeviceAccess.init) }
    var thisDevice: ThisDevice? { devices.map { ThisDevice($0, model: hardware, chosen: chosenDevice) } }

    // MARK: Signing in and out

    func signIn(address: String, privately: Bool, authenticate: Authenticate) async throws {
        guard let store = StoreAddress(address) else {
            throw APIError.offline("Enter your store’s address, such as store.example.com. It has to use https.")
        }
        try await Self.check(store, client: makeClient(store, nil))
        try await exchange(store: store, privately: privately, authenticate: authenticate)
    }

    /// Admin rights last only a while after signing in; this renews them without leaving the current screen.
    func renewSignIn(authenticate: Authenticate) async throws {
        guard let old = session, let oldClient = api else { return }
        try await exchange(store: old.store, privately: false, authenticate: authenticate)
        try? await oldClient.perform("POST", "/auth/app/logout")
        admin.unlock()
    }

    private func exchange(store: StoreAddress, privately: Bool, authenticate: Authenticate) async throws {
        let login = WebLogin()
        var extra: [String: String] = [:]
        #if DEBUG
        // Picks the user on a store running with ALLOW_DEV_LOGIN=1 and no identity provider; ignored by any other.
        let env = ProcessInfo.processInfo.environment
        extra["email"] = env["IPA_STORE_DEV_EMAIL"]
        extra["admin"] = env["IPA_STORE_DEV_ADMIN"]
        #endif
        let callback = try await authenticate(login.url(for: store, extra: extra), privately)
        let code = try login.code(from: callback)
        let issued: AppTokenResponse = try await makeClient(store, nil)
            .send("POST", "/auth/app/token", body: ["code": .string(code), "code_verifier": .string(login.verifier)])
        let me: Me = try await makeClient(store, issued.token).get("/api/me")
        let saved = SavedSession(store: store, token: issued.token, me: me)
        if let old = session, old.store != store || old.me.id != me.id { forget() }
        keychain.save(saved)
        defaults.set(store.origin, forKey: Self.addressKey)
        begin(saved)
    }

    private static func check(_ store: StoreAddress, client: APIClient) async throws {
        struct Config: Decodable { let login: Bool }
        do {
            let config: Config = try await client.get("/auth/app/config")
            guard config.login else { throw APIError.offline("\(store.display) has no sign-in set up yet. Ask its admin.") }
        } catch let e as APIError {
            switch e {
            case .http(404, _), .badResponse:
                throw APIError.offline("\(store.display) isn’t an IPA Store, or runs a version too old for this app.")
            default: throw e
            }
        }
    }

    private func begin(_ saved: SavedSession) {
        session = saved
        api = makeClient(saved.store, saved.token)
        suggestedAddress = saved.store.origin
        signedOutReason = nil
        chosenDevice = defaults.object(forKey: deviceKey(saved.store)) as? Int
    }

    func signOut() async {
        let client = api
        endSession(reason: nil)
        try? await client?.perform("POST", "/auth/app/logout")
    }

    private func endSession(reason: String?) {
        keychain.clear()
        forget()
        signedOutReason = reason
    }

    private func forget() {
        session = nil
        api = nil
        apps = nil; devices = nil; reports = nil; loadError = nil; notice = nil
        installs = [:]; chosenDevice = nil
        watching?.cancel()
        IconCache.shared.clear()
        navigator.reset()
        admin.reset()
    }

    func open(link: URL) {
        guard session == nil, let store = StoreAddress(connectLink: link) else { return }
        suggestedAddress = store.origin  // only filled in; the user still taps Sign In
    }

    // MARK: Requests

    /// Runs a request with the current session; a 401 for that session signs out.
    func request<T>(_ work: (APIClient) async throws -> T) async throws -> T {
        guard let client = api else { throw APIError.notAuthenticated }
        do {
            let value = try await work(client)
            // the answer to a session that ended meanwhile must not reach the next one
            guard client.token == api?.token else { throw CancellationError() }
            return value
        } catch APIError.notAuthenticated where client.token == api?.token {
            endSession(reason: APIError.notAuthenticated.errorDescription)
            throw APIError.notAuthenticated
        }
    }

    /// Runs an action the user started: errors are shown, and so is the message it returns.
    @discardableResult
    func act(_ work: () async throws -> String?) async -> Bool {
        do {
            if let text = try await work() { notice = Notice(kind: .success, text: text) }
            return true
        } catch {
            show(error)
            return false
        }
    }

    func show(_ error: Error) {
        guard !(error is CancellationError), error as? APIError != .notAuthenticated else { return }
        if error as? APIError == .adminSignInExpired { admin.lock(); return }
        notice = Notice(kind: .error, text: error.localizedDescription)
    }

    func refresh() async {
        guard api != nil else { return }
        do {
            async let me: Me = request { try await $0.get("/api/me") }
            async let apps: [StoreApp] = request { try await $0.get("/api/apps") }
            async let devices: [Device] = request { try await $0.get("/api/devices/mine") }
            async let reports: [Report] = request { try await $0.get("/api/reports/mine") }
            let loaded = try await (me, apps, devices, reports)
            if session?.me != loaded.0, var s = session {
                s.me = loaded.0
                session = s
                keychain.save(s)
            }
            (self.apps, self.devices, self.reports) = (loaded.1, loaded.2, loaded.3)
            loadError = nil
            await loadInstalls()
        } catch is CancellationError {
        } catch {
            loadError = error.localizedDescription
        }
        if me?.isAdmin == true { await admin.refreshCounts() }
    }

    func reload(app id: Int) async {
        guard let app: StoreApp = try? await request({ try await $0.get("/api/apps/\(id)") }) else { return }
        if let i = apps?.firstIndex(where: { $0.id == id }) { apps?[i] = app }
    }

    // MARK: Installing

    func status(of app: StoreApp) -> InstallStatus { InstallStatus.of(app, record: installs[app.id]) }

    var updates: [StoreApp] { (apps ?? []).filter { status(of: $0).needsAttention } }

    /// Hands the install to iOS, which asks the user to confirm and shows the progress on the Home Screen.
    func install(_ app: StoreApp, open: (URL) async -> Bool) async {
        await act {
            let link: InstallLink = try await request {
                try await $0.send("POST", "/api/apps/\(app.id)/install-link", body: ["device_id": thisDevice?.device.map { .int($0.id) } ?? .null])
            }
            guard let url = URL(string: link.itmsUrl), url.scheme == "itms-services" else { throw APIError.badResponse }
            guard await open(url) else { throw APIError.offline("iOS didn’t accept the install. Installing works on a real iPhone or iPad only.") }
            watch(app)
            return nil
        }
    }

    /// The store knows an install happened once iOS downloads the app, a moment after the user agreed.
    private func watch(_ app: StoreApp) {
        watching?.cancel()
        watching = Task {
            for _ in 0..<30 where !Task.isCancelled {
                try? await Task.sleep(for: .seconds(2))
                guard !Task.isCancelled else { return }
                await loadInstalls()
                if let v = app.publishedVersion, installs[app.id]?.versionId == v.id, status(of: app) == .installed { return }
            }
        }
    }

    func loadInstalls() async {
        guard let device = thisDevice?.device else { installs = [:]; return }
        await handOverLocalRecords(to: device)
        guard let list: [InstallRecord] = try? await request({ try await $0.get("/api/installs", query: ["device_id": String(device.id)]) }),
              thisDevice?.device?.id == device.id else { return }
        installs = Dictionary(list.map { ($0.appId, $0) }) { $1 }
    }

    /// Records that `app` is installed here: the version with this id, or an older one the store can't name.
    func markInstalled(_ app: StoreApp, versionId: Int?) async {
        await act {
            guard let device = thisDevice?.device else { return nil }
            installs[app.id] = try await put(app.id, versionId: versionId, device: device)
            return nil
        }
    }

    func markNotInstalled(_ app: StoreApp) async {
        await act {
            guard let device = thisDevice?.device else { return nil }
            try await request { try await $0.perform("DELETE", "/api/installs/\(app.id)?device_id=\(device.id)") }
            installs[app.id] = nil
            return nil
        }
    }

    private func put(_ appId: Int, versionId: Int?, device: Device) async throws -> InstallRecord {
        try await request {
            try await $0.send("PUT", "/api/installs/\(appId)", body: ["device_id": .int(device.id), "version_id": versionId.map { .int($0) } ?? .null])
        }
    }

    func choose(_ device: Device) async {
        guard let store = session?.store else { return }
        chosenDevice = device.id
        defaults.set(device.id, forKey: deviceKey(store))
        installs = [:]
        await loadInstalls()
    }

    private func deviceKey(_ store: StoreAddress) -> String { "device.\(store.origin)" }

    /// 0.5.0-rc.1 kept its install records on the device; the store has them now.
    private func handOverLocalRecords(to device: Device) async {
        struct Old: Decodable { let versionId: Int }
        guard let store = session?.store, let data = defaults.data(forKey: "installs.\(store.origin)") else { return }
        for (appId, old) in (try? JSONDecoder().decode([Int: Old].self, from: data)) ?? [:] {
            do { _ = try await put(appId, versionId: old.versionId, device: device) } catch APIError.http(404, _) {
                // the app or version is gone
            } catch { return }  // try again next time
        }
        defaults.removeObject(forKey: "installs.\(store.origin)")
    }

    // MARK: Devices and reports

    func rename(_ device: Device, to name: String) async {
        await act {
            let d: Device = try await request { try await $0.send("PATCH", "/api/devices/\(device.id)", body: ["name": .string(name)]) }
            if let i = devices?.firstIndex(where: { $0.id == d.id }) { devices?[i] = d }
            return nil
        }
    }

    func report(_ app: StoreApp, kind: ReportKind, text: String) async throws {
        let r: Report = try await request {
            try await $0.send("POST", "/api/apps/\(app.id)/reports", body: ["kind": .string(kind.rawValue), "text": .string(text)])
        }
        reports = [r] + (reports ?? [])
        notice = Notice(kind: .success, text: "Report #\(r.id) was sent to the admins.")
    }
}
