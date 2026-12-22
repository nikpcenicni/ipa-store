import Foundation

enum CategoryFilter: Hashable, Sendable {
    case all, uncategorized, category(Category)

    init(_ category: Category?) { self = category.map(CategoryFilter.category) ?? .uncategorized }

    var label: String {
        switch self {
        case .all: "All Apps"
        case .uncategorized: "More Apps"
        case .category(let c): c.label
        }
    }

    var symbol: String {
        switch self {
        case .all: "square.grid.2x2"
        case .uncategorized: "ellipsis.circle"
        case .category(let c): c.symbol
        }
    }

    func matches(_ app: StoreApp) -> Bool { self == .all || self == CategoryFilter(app.category) }
}

enum InstallFilter: String, CaseIterable, Identifiable {
    case all = "All", installed = "Installed", notInstalled = "Not Installed"
    var id: String { rawValue }

    /// Installed apps start with the ones that need something.
    func apply(_ apps: [StoreApp], status: (StoreApp) -> InstallStatus) -> [StoreApp] {
        switch self {
        case .all: apps
        case .installed: apps.filter { status($0).needsAttention } + apps.filter { status($0) == .installed }
        case .notInstalled: apps.filter { status($0) == .notInstalled }
        }
    }
}

enum AppSort: String, CaseIterable, Identifiable {
    case name = "Name", rating = "Top Rated", updated = "Recently Updated"
    var id: String { rawValue }
}

extension StoreApp {
    var updatedAt: Date { publishedVersion.flatMap { $0.signedAt ?? $0.releasedAt ?? $0.createdAt } ?? .distantPast }
}

enum Catalog {
    static func filter(_ apps: [StoreApp], query: String, category: CategoryFilter) -> [StoreApp] {
        let q = query.trimmingCharacters(in: .whitespacesAndNewlines)
        return apps.filter { a in
            category.matches(a) && (q.isEmpty || [a.name, a.developer ?? "", a.description ?? ""].contains { $0.localizedStandardContains(q) })
        }
    }

    static func sort(_ apps: [StoreApp], by sort: AppSort) -> [StoreApp] {
        apps.sorted { a, b in
            switch sort {
            case .rating where a.rating.average != b.rating.average: return (a.rating.average ?? 0) > (b.rating.average ?? 0)
            case .rating where a.rating.count != b.rating.count: return a.rating.count > b.rating.count
            case .updated where a.updatedAt != b.updatedAt: return a.updatedAt > b.updatedAt
            default: return a.name.localizedStandardCompare(b.name) == .orderedAscending
            }
        }
    }

    /// The categories in use, in display order; apps without one come last.
    static func categories(in apps: [StoreApp]) -> [CategoryFilter] {
        (Category.known.map(CategoryFilter.category) + [.category(.unknown), .uncategorized]).filter { c in apps.contains(where: c.matches) }
    }
}

/// What an admin can do next with an app's newest version. Only the newest version is ever offered for signing.
enum NextStep: Equatable {
    case sign(AppVersion), retry(AppVersion), busy(AppVersion), publish(AppVersion), live(AppVersion), none

    init(_ app: AdminApp) {
        guard let v = VersionOrder.newestFirst(app.versions).first else { self = .none; return }
        switch v.status {
        case .new: self = .sign(v)
        case .failed: self = .retry(v)
        case .downloading, .signing: self = .busy(v)
        case .signed: self = .publish(v)
        case .published: self = .live(v)
        case .superseded, .unpublished, .unknown: self = .none
        }
    }

    var isActionable: Bool {
        switch self {
        case .sign, .retry, .publish: true
        case .busy, .live, .none: false
        }
    }
}

enum BundleID {
    /// Why a bundle ID override is invalid (the store's own rule), or nil when it is valid or blank.
    static func problem(_ text: String) -> String? {
        let t = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if t.isEmpty { return nil }
        if t.count > 155 { return "At most 155 characters." }
        return t.wholeMatch(of: /[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)+/) == nil
            ? "Use a reverse-DNS ID such as com.example.app: letters, digits, “-” and dots." : nil
    }
}
