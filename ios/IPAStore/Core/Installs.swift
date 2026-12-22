import Foundation

/// What the store last delivered of an app to this device, from Safari or from here. iOS doesn't let an app see which
/// other apps are installed, so the store's record, corrected by the user, is the closest it gets.
struct InstallRecord: Decodable, Equatable, Sendable {
    let appId: Int
    /// nil: some older version.
    let versionId: Int?
    let version: String?
    let buildVersion: String?
    let signedAt: Date?
}

/// This app's own identity; for itself the installed version is known for certain.
struct RunningApp: Sendable {
    let bundleId: String
    let version: String
    let build: String

    static let current = RunningApp(bundleId: Bundle.main.bundleIdentifier ?? "",
                                    version: Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "",
                                    build: Bundle.main.infoDictionary?["CFBundleVersion"] as? String ?? "")

    func isSame(as app: StoreApp) -> Bool { bundleId == app.publishedVersion?.signedBundleId ?? app.bundleId }
}

enum InstallStatus: Equatable, Sendable {
    case notInstalled
    case installed
    case update(from: String?)
    /// The same version was signed again after it was installed. iOS keeps the old copy when it is installed over, so
    /// the app has to be deleted first.
    case resigned

    static func of(_ app: StoreApp, record: InstallRecord?, running: RunningApp = .current) -> InstallStatus {
        guard let live = app.publishedVersion else { return .notInstalled }
        var installed: (version: String, build: String?)
        if running.isSame(as: app) {
            installed = (running.version, running.build)
        } else if let record {
            if record.versionId == live.id { return wasResigned(live, since: record) ? .resigned : .installed }
            guard let version = record.version else { return .update(from: nil) }
            installed = (version, record.buildVersion)
        } else {
            return .notInstalled
        }
        let order = [VersionOrder.compare(live.version, installed.version), VersionOrder.compare(live.buildVersion, installed.build)]
            .first { $0 != .orderedSame } ?? .orderedSame
        switch order {
        case .orderedDescending: return .update(from: installed.version)
        case .orderedAscending: return .installed
        case .orderedSame:
            if let record, record.versionId == live.id, wasResigned(live, since: record) { return .resigned }
            return .installed
        }
    }

    private static func wasResigned(_ live: AppVersion, since record: InstallRecord) -> Bool {
        guard let signed = live.signedAt else { return false }
        return record.signedAt.map { signed > $0 } ?? true
    }

    var needsAttention: Bool {
        switch self {
        case .update, .resigned: true
        case .notInstalled, .installed: false
        }
    }
}

/// Whether this account can install at all: the store requires an approved device.
enum DeviceAccess: Equatable, Sendable {
    case approved, pending, unregistered

    init(_ devices: [Device]) {
        self = devices.contains { $0.status == .approved } ? .approved : devices.contains { $0.status == .pending } ? .pending : .unregistered
    }
}
