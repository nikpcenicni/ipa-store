import Foundation

// The shapes of docs/api-contract.md. Enumerations accept values they don't know (`.unknown`), so an older app keeps
// working against a newer store.

protocol LenientEnum: RawRepresentable, Decodable, Sendable where RawValue == String {
    static var unknown: Self { get }
}

extension LenientEnum {
    init(from decoder: Decoder) throws {
        self = Self(rawValue: try decoder.singleValueContainer().decode(String.self)) ?? .unknown
    }
}

struct Me: Codable, Equatable, Sendable {
    let id: Int
    let email: String
    let name: String
    let isAdmin: Bool

    var displayName: String { name.isEmpty ? (email.isEmpty ? "Signed in" : email) : name }
}

struct AppTokenResponse: Decodable, Sendable {
    let token: String
    let expiresAt: Date
    let adminExpiresAt: Date?
}

enum Category: String, LenientEnum, CaseIterable, Identifiable {
    case games, entertainment, photoVideo = "photo-video", social, utilities, lifestyle, developer, other
    case unknown

    /// Display order, as on the web store.
    static let known: [Category] = [.games, .entertainment, .photoVideo, .social, .utilities, .lifestyle, .developer, .other]
    var id: String { rawValue }

    var label: String {
        switch self {
        case .games: "Games"
        case .entertainment: "Entertainment"
        case .photoVideo: "Photo & Video"
        case .social: "Social"
        case .utilities: "Utilities"
        case .lifestyle: "Lifestyle"
        case .developer: "Developer"
        case .other, .unknown: "Other"
        }
    }

    var symbol: String {
        switch self {
        case .games: "gamecontroller"
        case .entertainment: "popcorn"
        case .photoVideo: "camera"
        case .social: "bubble.left.and.bubble.right"
        case .utilities: "wrench.and.screwdriver"
        case .lifestyle: "leaf"
        case .developer: "hammer"
        case .other, .unknown: "square.grid.2x2"
        }
    }
}

struct RatingSummary: Decodable, Equatable, Sendable {
    let average: Double?
    let count: Int
    let histogram: [String: Int]
}

enum VersionStatus: String, LenientEnum {
    case new, downloading, signing, signed, published, superseded, unpublished, failed, unknown
    var isBusy: Bool { self == .downloading || self == .signing }
}

struct AppVersion: Decodable, Equatable, Identifiable, Sendable {
    let id: Int
    let appId: Int
    let version: String
    let buildVersion: String?
    let status: VersionStatus
    let size: Int64?
    let createdAt: Date?
    let signedAt: Date?
    let releasedAt: Date?
    let error: String?
    let notes: String?
    let signedBundleId: String?
    /// nil until the file was downloaded.
    var sha256: String? = nil
    /// An admin uploaded its file, also when a source has taken it over since.
    var uploaded: Bool? = nil
}

struct StoreApp: Decodable, Equatable, Identifiable, Sendable {
    let id: Int
    let bundleId: String
    let name: String
    let developer: String?
    let iconUrl: String?
    let description: String?
    let replacesApp: String?
    let category: Category?
    let rating: RatingSummary
    let publishedVersion: AppVersion?
}

struct Review: Decodable, Equatable, Identifiable, Sendable {
    let id: Int
    let rating: Int
    let text: String?
    let version: String?
    let author: String
    let updatedAt: Date
    let mine: Bool
}

struct ReviewList: Decodable, Equatable, Sendable {
    let summary: RatingSummary
    let mine: Review?
    let reviews: [Review]
}

enum ReportKind: String, LenientEnum, CaseIterable, Identifiable {
    case wontInstall = "wont-install", crashes, featureBroken = "feature-broken", outdated, other
    case unknown

    static let known: [ReportKind] = [.wontInstall, .crashes, .featureBroken, .outdated, .other]
    var id: String { rawValue }

    var label: String {
        switch self {
        case .wontInstall: "Won’t install"
        case .crashes: "Crashes or won’t open"
        case .featureBroken: "A feature doesn’t work"
        case .outdated: "Newer version available"
        case .other, .unknown: "Something else"
        }
    }
}

enum ReportStatus: String, LenientEnum { case open, resolved, unknown }

struct Report: Decodable, Equatable, Identifiable, Sendable {
    let id: Int
    let appId: Int
    let appName: String?
    let version: String?
    let kind: ReportKind
    let text: String
    let status: ReportStatus
    let adminNote: String?
    let createdAt: Date
    let resolvedAt: Date?
    let userEmail: String?
}

enum DeviceStatus: String, LenientEnum, CaseIterable {
    case pending, approved, rejected, disabled, unknown
}

struct Device: Decodable, Equatable, Identifiable, Sendable {
    let id: Int
    let udid: String
    let name: String
    let model: String
    let osVersion: String
    let iosVersion: String?
    let status: DeviceStatus
    let userId: Int?
    let createdAt: Date
    // admin list only
    let userEmail: String?
    let claimEmail: String?
    /// Set while the app sync profile is installed (own devices only): the store knows what is on the device.
    var appSync: AppSync? = nil
    /// Whether Apple's signature showed that the device itself sent its UDID. Nil when imported, or enrolled before 0.6.
    var udidVerified: Bool? = nil

    struct AppSync: Decodable, Equatable, Sendable { let lastSyncAt: Date? }

    var displayName: String { name.isEmpty ? "Unnamed device" : name }

    var osLabel: String? {
        if let iosVersion { return "iOS \(iosVersion)" }
        return osVersion.isEmpty ? nil : "Build \(osVersion)"
    }
}

struct InstallLink: Decodable, Sendable {
    let itmsUrl: String
}

// MARK: - Admin

struct Quota: Decodable, Equatable, Sendable {
    let counted: Int
    let limit: Int
    let warnAt: Int
    let warning: Bool
    let blocked: Bool
}

struct DeviceList: Decodable, Sendable {
    let devices: [Device]
    let quota: Quota
}

struct ApproveResult: Decodable, Sendable {
    let jobId: Int?
}

struct JobRef: Decodable, Sendable {
    let jobId: Int
}

struct AdminApp: Decodable, Equatable, Identifiable, Sendable {
    let id: Int
    let bundleId: String
    let name: String
    let developer: String?
    let iconUrl: String?
    let description: String?
    let replacesApp: String?
    let category: Category?
    let sourceCategory: Category?
    let categoryOverride: Bool
    let sourceIds: [Int?]
    let versions: [AppVersion]
    let signingBundleId: String?
    let resignNeeded: Bool
    /// nil from a store before 0.5.0.
    var installs: InstallCount? = nil
}

/// On how many approved devices an app is; `synced` of them reported it through app sync.
struct InstallCount: Decodable, Equatable, Sendable {
    let devices: Int
    let synced: Int
}

struct AppInstalls: Decodable, Sendable {
    struct On: Decodable, Equatable, Identifiable, Sendable {
        let deviceId: Int
        let deviceName: String
        let model: String
        let userName: String?
        let userEmail: String?
        let version: String?
        let isLive: Bool
        let lastSyncAt: Date
        var id: Int { deviceId }
        var owner: String { [userName, userEmail].compactMap { $0 }.first { !$0.isEmpty } ?? "No owner" }
    }
    let devices: Int
    let synced: Int
    let on: [On]
}

enum SourceKind: String, LenientEnum { case altstore, github, unknown }

struct Source: Decodable, Equatable, Identifiable, Sendable {
    let id: Int
    let name: String
    let url: String
    let kind: SourceKind
    let lastSyncedAt: Date?
    let lastStatus: String?
    let assetPattern: String?
    let includePrereleases: Bool
    let appId: Int?
    let autoSign: Bool
    let autoPublish: Bool
    let nextAutoSyncAt: Date?

    var syncError: String? { lastStatus.flatMap { $0.hasPrefix("error") ? $0 : nil } }
}

struct SyncResult: Decodable, Sendable {
    let newVersions: Int
    let notModified: Bool
    let autoSignJobs: [Int]
}

struct GithubPreview: Decodable, Sendable {
    struct Item: Decodable, Sendable, Identifiable {
        let tag: String
        let version: String
        let asset: String
        let size: Int64?
        let prerelease: Bool
        var id: String { tag + asset }
    }
    let repo: String
    let releases: Int
    let matching: Int
    let items: [Item]
}

enum JobKind: String, LenientEnum {
    case sign, resignAll = "resign_all", appleSync = "apple_sync", appleCertificate = "apple_certificate", unknown

    var label: String {
        switch self {
        case .sign: "Sign"
        case .resignAll: "Re-sign all apps"
        case .appleSync: "Sync with Apple"
        case .appleCertificate: "Generate certificate"
        case .unknown: "Job"
        }
    }
}

enum JobStatus: String, LenientEnum {
    case queued, running, succeeded, failed, unknown
    var isActive: Bool { self == .queued || self == .running }
}

struct Job: Decodable, Equatable, Identifiable, Sendable {
    let id: Int
    let kind: JobKind
    let status: JobStatus
    let targetVersionId: Int?
    let createdAt: Date
    let startedAt: Date?
    let finishedAt: Date?
    let log: String?
    let error: String?
    let auto: String?
}

struct UserSummary: Decodable, Equatable, Identifiable, Sendable {
    let id: Int
    let email: String
    let name: String
    let isAdmin: Bool
    let lastLoginAt: Date?
    let devices: [String: Int]

    var displayName: String { name.isEmpty ? (email.isEmpty ? "User \(id)" : email) : name }
}

struct AuditEntry: Decodable, Equatable, Identifiable, Sendable {
    let id: Int
    let createdAt: Date?
    let actorEmail: String?
    let actorName: String?
    let action: String
    let target: String?
    let detail: String?
}

struct AuditPage: Decodable, Sendable {
    let items: [AuditEntry]
    let nextBefore: Int?
}

struct SigningExpiry: Decodable, Equatable, Sendable {
    let expiresAt: Date?
    let source: String?
    let manualExpiresAt: Date?
    let daysLeft: Int?
    let warning: Bool
    let expired: Bool
}

struct SigningStatus: Decodable, Equatable, Sendable {
    let warnDays: Int
    let certificate: SigningExpiry
    let profile: SigningExpiry
    let profilePresent: Bool
    let profileChanged: Bool
    let lastResignAt: Date?
    /// The MDM push certificate of app sync; nil while app sync is off, and from stores before 0.6.
    var pushCertificate: SigningExpiry? = nil
}

struct AppleStatus: Decodable, Equatable, Sendable {
    struct Certificate: Decodable, Equatable, Sendable { let p12Present: Bool }
    let enabled: Bool
    let autoSync: Bool
    let configured: Bool
    let issues: [String]
    let certificate: Certificate
    let lastSyncAt: Date?
    let lastError: String?

    /// Approving a device registers it with Apple and re-signs without anyone visiting the portal.
    var isAutomatic: Bool { enabled && autoSync && configured }
}
