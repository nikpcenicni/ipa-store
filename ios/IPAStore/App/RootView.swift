import SwiftUI

struct RootView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.scenePhase) private var phase

    var body: some View {
        @Bindable var model = model
        Group {
            // a new identity per account, so nothing on screen carries over
            if let session = model.session { MainView().id(session.id) } else { ConnectView() }
        }
        .animation(.default, value: model.session?.id)
        .overlay(alignment: .bottom) { NoticeToast() }
        .alert("Something went wrong", isPresented: Binding { model.notice?.kind == .error } set: { if !$0 { model.notice = nil } }) {
            Button("OK") {}
        } message: {
            Text(model.notice?.text ?? "")
        }
        .onOpenURL { model.open(link: $0) }
        .task(id: model.session?.token) { await model.refresh() }
        .onChange(of: phase) { old, new in
            // back from the install prompt, Safari or Settings: things may have changed
            if new == .active, old != .active, model.apps != nil { Task { await model.refresh() } }
        }
    }
}

/// Tabs in compact width, a sidebar in regular width.
struct MainView: View {
    @Environment(\.horizontalSizeClass) private var width
    @Environment(Navigator.self) private var navigator

    var body: some View {
        Group {
            if width == .regular { SidebarLayout() } else { TabLayout() }
        }
        .onChange(of: width, initial: true) { navigator.adapt(regular: width == .regular) }
    }
}

private struct TabLayout: View {
    @Environment(AppModel.self) private var model
    @Environment(AdminModel.self) private var admin
    @Environment(Navigator.self) private var navigator

    var body: some View {
        TabView(selection: Binding { navigator.tab } set: { navigator.select($0) }) {
            tab(.apps)
            tab(.updates).badge(model.updates.count)
            if model.me?.isAdmin == true { tab(.admin).badge(admin.badge) }
            tab(.account)
        }
        .minimizingTabBar()
    }

    private func tab(_ tab: AppTab) -> some View {
        NavigationStack(path: navigator.path(tab)) {
            ScreenView(screen: tab.root)
                .toolbar { ToolbarItem(placement: .topBarLeading) { AccountMenu() } }
                .routes()
        }
            .tabItem { Label(tab.root.title, systemImage: tab.root.symbol) }
            .tag(tab)
    }
}

private struct SidebarLayout: View {
    enum Item: Hashable { case screen(Screen), category(CategoryFilter) }

    @Environment(AppModel.self) private var model
    @Environment(AdminModel.self) private var admin
    @Environment(Navigator.self) private var navigator

    private var selection: Binding<Item?> {
        Binding {
            navigator.screen == .apps ? .category(navigator.category) : .screen(navigator.screen)
        } set: { item in
            switch item {
            case .screen(let s): navigator.open(s)
            case .category(let c): navigator.open(c)
            case nil: break
            }
        }
    }

    var body: some View {
        NavigationSplitView {
            List(selection: selection) {
                Section {
                    row(.category(.all), CategoryFilter.all.label, CategoryFilter.all.symbol)
                    row(.updates, badge: model.updates.count)
                }
                let categories = Catalog.categories(in: model.apps ?? [])
                if categories.count > 1 {
                    Section("Categories") {
                        ForEach(categories, id: \.self) { row(.category($0), $0.label, $0.symbol) }
                    }
                }
                if model.me?.isAdmin == true {
                    Section("Admin") {
                        ForEach(Screen.adminScreens, id: \.self) { row($0, badge: badge($0)) }
                    }
                }
                Section("You") {
                    row(.myDevices)
                    row(.myReports)
                    row(.account)
                }
            }
            .navigationTitle(model.session?.store.display ?? "IPA Store")
            .navigationBarTitleDisplayMode(.inline)
            .navigationSplitViewColumnWidth(min: 240, ideal: 280)
            .toolbar { ToolbarItem(placement: .topBarTrailing) { AccountMenu() } }
        } detail: {
            NavigationStack(path: navigator.detailPath) {
                // a new identity per row, so scroll position and search don't carry over between places
                ScreenView(screen: navigator.screen).id(navigator.screen).routes()
            }
        }
        .navigationSplitViewStyle(.balanced)
    }

    private func badge(_ s: Screen) -> Int {
        switch s {
        case .adminDevices: admin.pendingDevices
        case .adminReports: admin.openReports
        case .adminApps: admin.appsToDo
        case .adminSigning: admin.signingAlerts.count
        default: 0
        }
    }

    private func row(_ s: Screen, badge: Int = 0) -> some View { row(.screen(s), s.title, s.symbol, badge) }

    private func row(_ item: Item, _ title: String, _ symbol: String, _ badge: Int = 0) -> some View {
        Label(title, systemImage: symbol).badge(badge).tag(item)
    }
}

struct ScreenView: View {
    let screen: Screen

    var body: some View {
        switch screen {
        case .apps: AppsView()
        case .updates: UpdatesView()
        case .account: AccountView()
        case .myDevices: MyDevicesView()
        case .myReports: MyReportsView()
        case .adminHome: AdminHomeView().adminGate()
        case .adminDevices: AdminDevicesView().adminGate()
        case .adminApps: LibraryView().adminGate()
        case .adminSources: SourcesView().adminGate()
        case .adminReports: AdminReportsView().adminGate()
        case .adminSigning: SigningView().adminGate()
        case .adminJobs: JobsView().adminGate()
        case .adminPeople: PeopleView().adminGate()
        case .adminAudit: AuditView().adminGate()
        }
    }
}

private extension View {
    func routes() -> some View {
        navigationDestination(for: Route.self) { route in
            switch route {
            case .screen(let s): ScreenView(screen: s)
            case .app(let id): AppDetailView(appId: id)
            case .adminApp(let id): AdminAppView(appId: id).adminGate()
            case .source(let id): SourceView(sourceId: id).adminGate()
            case .job(let id): JobView(jobId: id).adminGate()
            case .userDevices(let id): AdminDevicesView(userId: id).adminGate()
            }
        }
    }
}
