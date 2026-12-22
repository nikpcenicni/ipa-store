import Observation
import SwiftUI

/// A top-level place. On iPhone these sit behind four tabs; on iPad each is a sidebar row.
enum Screen: Hashable, Sendable {
    case apps, updates
    case account, myDevices, myReports
    case adminHome, adminDevices, adminApps, adminSources, adminReports, adminSigning, adminJobs, adminPeople, adminAudit

    var tab: AppTab {
        switch self {
        case .apps: .apps
        case .updates: .updates
        case .account, .myDevices, .myReports: .account
        case .adminHome, .adminDevices, .adminApps, .adminSources, .adminReports, .adminSigning, .adminJobs, .adminPeople, .adminAudit: .admin
        }
    }

    var title: String {
        switch self {
        case .apps: "Apps"
        case .updates: "Updates"
        case .account: "Account"
        case .myDevices: "My Devices"
        case .myReports: "My Reports"
        case .adminHome: "Admin"
        case .adminDevices: "Devices"
        case .adminApps: "Library"
        case .adminSources: "Sources"
        case .adminReports: "Reports"
        case .adminSigning: "Signing"
        case .adminJobs: "Jobs"
        case .adminPeople: "People"
        case .adminAudit: "Audit Log"
        }
    }

    var symbol: String {
        switch self {
        case .apps: "square.grid.2x2"
        case .updates: "arrow.down.circle"
        case .account: "person.crop.circle"
        case .myDevices, .adminDevices: "ipad.and.iphone"
        case .myReports, .adminReports: "exclamationmark.bubble"
        case .adminHome: "gearshape.2"
        case .adminApps: "shippingbox"
        case .adminSources: "folder"
        case .adminSigning: "signature"
        case .adminJobs: "clock.arrow.2.circlepath"
        case .adminPeople: "person.2"
        case .adminAudit: "list.bullet.clipboard"
        }
    }

    static let adminScreens: [Screen] = [.adminDevices, .adminApps, .adminSources, .adminReports, .adminSigning, .adminJobs, .adminPeople, .adminAudit]
}

enum AppTab: Hashable, Sendable, CaseIterable {
    case apps, updates, admin, account

    var root: Screen {
        switch self {
        case .apps: .apps
        case .updates: .updates
        case .admin: .adminHome
        case .account: .account
        }
    }
}

/// A place reached from a screen.
enum Route: Hashable, Sendable {
    case screen(Screen)
    case app(Int)
    case adminApp(Int)
    case source(Int)
    case job(Int)
    case userDevices(Int)
}

/// Where the user is, in a form both layouts share: an iPad window can change between them at any time (Split View,
/// Stage Manager), and so can a large iPhone when it rotates.
@MainActor @Observable
final class Navigator {
    var category: CategoryFilter = .all
    /// The open sidebar row (regular width).
    private(set) var screen: Screen = .apps
    /// The open tab (compact width).
    var tab: AppTab = .apps
    private var paths: [AppTab: [Route]] = [:]
    private var regularPath: [Route] = []
    private(set) var isRegular: Bool?

    func path(_ tab: AppTab) -> Binding<[Route]> {
        Binding { self.paths[tab] ?? [] } set: { self.paths[tab] = $0 }
    }

    var detailPath: Binding<[Route]> {
        Binding { self.regularPath } set: { self.regularPath = $0 }
    }

    /// Tapping the open tab returns to its first screen (iOS 17 doesn't do that by itself with a bound path).
    func select(_ tab: AppTab) {
        if self.tab == tab { paths[tab] = [] } else { self.tab = tab }
    }

    func open(_ screen: Screen) {
        self.screen = screen
        regularPath = []
        tab = screen.tab
        paths[screen.tab] = screen == screen.tab.root ? [] : [.screen(screen)]
    }

    func open(_ category: CategoryFilter) {
        self.category = category
        open(.apps)
    }

    /// Carries the current place over when the width class changes.
    func adapt(regular: Bool) {
        defer { isRegular = regular }
        guard let was = isRegular, was != regular else { return }
        if regular {
            var path = paths[tab] ?? []
            screen = tab.root
            if case .screen(let s)? = path.first { screen = s; path.removeFirst() }
            // the admin hub only exists as a tab; its sidebar equivalent is the first admin row
            if screen == .adminHome { screen = .adminDevices }
            regularPath = path
        } else {
            tab = screen.tab
            paths[tab] = (screen == tab.root ? [] : [.screen(screen)]) + regularPath
        }
    }

    var isOnAccount: Bool { (isRegular == true ? screen : tab.root) == .account }

    func reset() {
        category = .all
        screen = .apps
        tab = .apps
        paths = [:]
        regularPath = []
    }
}
