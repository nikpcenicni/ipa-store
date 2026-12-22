import Observation
import SwiftUI

/// Everything behind `/api/admin`. Each screen loads what it shows; `refreshCounts` feeds the badges.
@MainActor @Observable
final class AdminModel {
    @ObservationIgnored weak var owner: AppModel?

    /// Admin access ended (it lasts as long as a web login); the screens ask to sign in again.
    private(set) var locked = false
    private(set) var devices: [Device]?
    private(set) var quota: Quota?
    private(set) var users: [UserSummary]?
    private(set) var apps: [AdminApp]?
    private(set) var sources: [Source]?
    private(set) var reports: [Report]?
    private(set) var jobs: [Job]?
    private(set) var signing: SigningStatus?
    private(set) var apple: AppleStatus?

    var pendingDevices: Int { devices?.count { $0.status == .pending } ?? 0 }
    var openReports: Int { reports?.count { $0.status == .open } ?? 0 }
    var appsToDo: Int { apps?.count { NextStep($0).isActionable } ?? 0 }
    var signingAlerts: [SigningAlert] { signing.map(SigningAlert.all) ?? [] }
    var badge: Int { pendingDevices + openReports }
    var hasActiveWork: Bool {
        jobs?.contains { $0.status.isActive } == true || apps?.contains { $0.versions.contains { $0.status.isBusy } } == true
    }

    func lock() { locked = true }
    func unlock() { locked = false }

    func reset() {
        locked = false
        devices = nil; quota = nil; users = nil; apps = nil; sources = nil
        reports = nil; jobs = nil; signing = nil; apple = nil
    }

    private func get<T: Decodable & Sendable>(_ path: String, _ query: [String: String] = [:]) async throws -> T {
        guard let owner else { throw CancellationError() }
        return try await owner.request { try await $0.get("/api/admin" + path, query: query) }
    }

    private func send<T: Decodable & Sendable>(_ method: String, _ path: String, _ body: [String: JSONValue]? = nil,
                                               timeout: TimeInterval = 30) async throws -> T {
        guard let owner else { throw CancellationError() }
        return try await owner.request { try await $0.send(method, "/api/admin" + path, body: body, timeout: timeout) }
    }

    private func perform(_ method: String, _ path: String) async throws {
        guard let owner else { throw CancellationError() }
        try await owner.request { try await $0.perform(method, "/api/admin" + path) }
    }

    // MARK: Loading

    func loadDevices() async throws {
        let list: DeviceList = try await get("/devices")
        (devices, quota) = (list.devices, list.quota)
    }
    func loadUsers() async throws { users = try await get("/users") }
    func loadApps() async throws { apps = try await get("/apps") }
    func loadSources() async throws { sources = try await get("/sources") }
    func loadReports() async throws { reports = try await get("/reports") }
    func loadJobs() async throws { jobs = try await get("/jobs", ["limit": "50"]) }
    func loadSigning() async throws { signing = try await get("/signing/status") }
    func loadApple() async throws { apple = try await get("/apple/status") }

    /// Loads together; the first error wins, but whatever else arrived is kept.
    func load(_ parts: (AdminModel) async throws -> Void...) async throws {
        var failure: Error?
        for part in parts {
            do { try await part(self) } catch { failure = failure ?? error }
            if failure as? APIError == .adminSignInExpired || failure is CancellationError { break }
        }
        if let failure { throw failure }
    }

    func refreshCounts() async {
        guard !locked else { return }
        do {
            try await load({ try await $0.loadDevices() }, { try await $0.loadReports() }, { try await $0.loadSigning() }, { try await $0.loadApps() })
        } catch APIError.adminSignInExpired {
            lock()
        } catch {}  // only badges; the screens report their own errors
    }

    // MARK: Devices

    func approve(_ d: Device) async throws -> String {
        let r: ApproveResult = try await send("POST", "/devices/\(d.id)/approve")
        if apple == nil { try? await loadApple() }
        try? await loadDevices()
        return Self.approvalMessage(d, job: r.jobId, apple: apple)
    }

    static func approvalMessage(_ d: Device, job: Int?, apple: AppleStatus?) -> String {
        guard let job else { return "Approved \(d.displayName). No published apps, so there is nothing to re-sign." }
        guard apple?.isAutomatic == true else {
            return "Approved \(d.displayName). Next: add it in the Apple Developer Portal, replace the profile on the server, then re-sign all apps."
        }
        return "Approved \(d.displayName). Job #\(job) registers it with Apple and re-signs every app."
            + (apple?.certificate.p12Present == false ? " It needs a distribution certificate first: generate one on the web." : "")
    }

    func reject(_ d: Device) async throws { try await changeDevice("POST", "/devices/\(d.id)/reject") }
    func disable(_ d: Device) async throws { try await changeDevice("POST", "/devices/\(d.id)/disable") }
    func rename(_ d: Device, to name: String) async throws { try await changeDevice("PATCH", "/devices/\(d.id)", ["name": .string(name)]) }

    func assign(_ d: Device, to email: String) async throws -> String {
        let r: Device = try await send("POST", "/devices/\(d.id)/assign", ["email": JSONValue(orNull: email)])
        try? await loadDevices()
        if let owner = r.userEmail { return "Linked \(d.displayName) to \(owner)." }
        if let claim = r.claimEmail { return "\(d.displayName) will be linked when \(claim) signs in." }
        return "\(d.displayName) has no owner now."
    }

    private func changeDevice(_ method: String, _ path: String, _ body: [String: JSONValue]? = nil) async throws {
        let _: Device = try await send(method, path, body)
        try? await loadDevices()
    }

    // MARK: Apps and versions

    func run(_ step: NextStep, for app: AdminApp) async throws -> String? {
        switch step {
        case .sign(let v), .retry(let v):
            let r: JobRef = try await send("POST", "/versions/\(v.id)/sign")
            try? await loadApps()
            return "Signing \(app.name) \(v.version) (job #\(r.jobId))."
        case .publish(let v):
            let _: AppVersion = try await send("POST", "/versions/\(v.id)/publish")
            try? await loadApps()
            await owner?.refresh()
            return "\(app.name) \(v.version) is live."
        case .busy, .live, .none:
            return nil
        }
    }

    func unpublish(_ v: AppVersion, of app: AdminApp) async throws -> String {
        let _: AppVersion = try await send("POST", "/versions/\(v.id)/unpublish")
        try? await loadApps()
        await owner?.refresh()
        return "Unpublished \(app.name) \(v.version)."
    }

    /// Changes only the settings passed in; `.null` clears one.
    func update(_ app: AdminApp, _ changes: [String: JSONValue]) async throws {
        let updated: AdminApp = try await send("PATCH", "/apps/\(app.id)", changes)
        if let i = apps?.firstIndex(where: { $0.id == updated.id }) { apps?[i] = updated }
    }

    func upload(_ file: URL) async throws -> String {
        guard let owner else { throw CancellationError() }
        let scoped = file.startAccessingSecurityScopedResource()
        defer { if scoped { file.stopAccessingSecurityScopedResource() } }
        let v: AppVersion = try await owner.request { try await $0.upload("/api/admin/apps/upload", file: file) }
        try? await loadApps()
        let name = apps?.first { $0.id == v.appId }?.name ?? "the app"
        return "Uploaded \(name) \(v.version). Sign it to continue."
    }

    // MARK: Sources

    func sync(_ s: Source) async throws -> String {
        let r: SyncResult = try await send("POST", "/sources/\(s.id)/sync", timeout: 300)
        try? await load({ try await $0.loadSources() }, { try await $0.loadApps() })
        if r.notModified { return "Nothing new in \(s.name)." }
        let auto = r.autoSignJobs.isEmpty ? "" : " \(r.autoSignJobs.count) queued for automatic signing."
        return "\(r.newVersions) new version\(r.newVersions == 1 ? "" : "s") in \(s.name)." + auto
    }

    func update(_ s: Source, _ changes: [String: JSONValue]) async throws {
        let updated: Source = try await send("PATCH", "/sources/\(s.id)", changes)
        if let i = sources?.firstIndex(where: { $0.id == updated.id }) { sources?[i] = updated }
    }

    func delete(_ s: Source) async throws {
        try await perform("DELETE", "/sources/\(s.id)")
        try? await load({ try await $0.loadSources() }, { try await $0.loadApps() })
    }

    func preview(_ url: String, pattern: String, prereleases: Bool) async throws -> GithubPreview {
        try await send("POST", "/sources/github/preview",
                       ["url": .string(url), "asset_pattern": .string(pattern), "include_prereleases": .bool(prereleases)], timeout: 60)
    }

    func add(_ body: [String: JSONValue]) async throws -> Source {
        let s: Source = try await send("POST", "/sources", body, timeout: 60)
        try? await loadSources()
        return s
    }

    // MARK: Reports, reviews, jobs, signing

    func resolve(_ r: Report, note: String) async throws {
        let _: Report = try await send("POST", "/reports/\(r.id)/resolve", ["note": JSONValue(orNull: note)])
        try? await loadReports()
    }

    func reopen(_ r: Report) async throws {
        let _: Report = try await send("POST", "/reports/\(r.id)/reopen")
        try? await loadReports()
    }

    func installs(of app: Int) async throws -> AppInstalls { try await get("/apps/\(app)/installs") }

    func delete(_ r: Review) async throws { try await perform("DELETE", "/reviews/\(r.id)") }

    func job(_ id: Int) async throws -> Job { try await get("/jobs/\(id)") }

    func audit(query: String, action: String, before: Int?) async throws -> AuditPage {
        var q = ["limit": "50"]
        if !query.isEmpty { q["q"] = query }
        if !action.isEmpty { q["action"] = action }
        if let before { q["before"] = String(before) }
        return try await get("/audit", q)
    }

    func resignAll() async throws -> String {
        let r: JobRef = try await send("POST", "/resign-all")
        try? await loadJobs()
        return "Re-signing every app (job #\(r.jobId))."
    }

    func syncApple() async throws -> String {
        let r: JobRef = try await send("POST", "/apple/sync")
        try? await loadJobs()
        return "Syncing with Apple (job #\(r.jobId)). Every app is re-signed afterwards."
    }

    func setExpiry(certificate: Date?, profile: Date?, pushCertificate: Date?) async throws {
        func day(_ d: Date?) -> JSONValue { d.map { .string($0.formatted(.iso8601.year().month().day())) } ?? .null }
        var dates = ["certificate_expires_at": day(certificate), "profile_expires_at": day(profile)]
        if signing?.pushCertificate != nil { dates["push_certificate_expires_at"] = day(pushCertificate) }
        signing = try await send("PUT", "/signing/expiry", dates)
    }
}

/// Something about the signing material an admin should act on.
struct SigningAlert: Equatable, Identifiable {
    enum Level { case warning, error }
    let id: String
    let level: Level
    let text: String

    static func all(_ s: SigningStatus) -> [SigningAlert] {
        var out: [SigningAlert] = []
        for (name, e) in [("certificate", s.certificate), ("profile", s.profile)] where e.warning {
            let what = name == "certificate" ? "The distribution certificate" : "The provisioning profile"
            if e.expired {
                out.append(.init(id: name, level: .error, text: "\(what) has expired. Apps can’t be installed, and stop opening, until it is renewed."))
            } else if let days = e.daysLeft {
                out.append(.init(id: name, level: .warning, text: "\(what) expires in \(days) day\(days == 1 ? "" : "s")."))
            }
        }
        if let e = s.pushCertificate, e.warning {
            if e.expired {
                out.append(.init(id: "push", level: .error, text: "The MDM push certificate has expired. App sync has stopped."))
            } else if let days = e.daysLeft {
                out.append(.init(id: "push", level: .warning, text: "The MDM push certificate expires in \(days) day\(days == 1 ? "" : "s"). Renew it with the same Apple Account."))
            }
        }
        if !s.profilePresent { out.append(.init(id: "missing", level: .error, text: "The provisioning profile is missing on the server.")) }
        if s.profileChanged {
            out.append(.init(id: "changed", level: .warning, text: "The profile changed since the apps were signed. Re-sign all apps."))
        }
        return out
    }
}
