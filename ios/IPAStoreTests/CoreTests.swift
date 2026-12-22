import CryptoKit
import Foundation
import Testing
@testable import IPAStore

struct StoreAddressTests {
    @Test(arguments: [
        ("store.example.com", "https://store.example.com"), ("  https://Store.Example.com/apps?x=1#y ", "https://store.example.com"),
        ("https://store.example.com:443", "https://store.example.com"), ("store.example.com:8443", "https://store.example.com:8443"),
        ("http://localhost:8000", "http://localhost:8000"), ("http://mac.local", "http://mac.local"),
    ])
    func accepts(_ input: String, _ origin: String) { #expect(StoreAddress(input)?.origin == origin) }

    @Test(arguments: ["", "   ", "http://store.example.com", "ftp://store.example.com", "store", "https://user:pw@store.example.com",
                      "javascript:alert(1)", "https://"])
    func refuses(_ input: String) { #expect(StoreAddress(input) == nil) }

    @Test func connectLink() {
        #expect(StoreAddress(connectLink: URL(string: "ipa-store://connect?url=https%3A%2F%2Fstore.example.com")!)?.origin == "https://store.example.com")
        #expect(StoreAddress(connectLink: URL(string: "ipa-store://connect?url=http%3A%2F%2Fstore.example.com")!) == nil)
        #expect(StoreAddress(connectLink: URL(string: "ipa-store://auth?code=x&url=https%3A%2F%2Fa.example")!) == nil)
    }
}

struct WebLoginTests {
    let store = StoreAddress("https://store.example.com")!

    @Test func startsWithAChallengeTheStoreAccepts() throws {
        let login = WebLogin()
        let items = try #require(URLComponents(url: login.url(for: store), resolvingAgainstBaseURL: false)?.queryItems)
        let challenge = try #require(items.first { $0.name == "code_challenge" }?.value)
        #expect(challenge.wholeMatch(of: /[A-Za-z0-9_\-]{43}/) != nil)
        #expect(challenge == WebLogin.base64URL(Data(SHA256.hash(data: Data(login.verifier.utf8)))))
        #expect(login.state.wholeMatch(of: /[A-Za-z0-9_\-]{16,128}/) != nil)
        #expect(WebLogin().verifier != login.verifier)
    }

    @Test func readsOnlyItsOwnCallback() throws {
        let login = WebLogin()
        #expect(try login.code(from: URL(string: "ipa-store://auth?code=abc&state=\(login.state)")!) == "abc")
        for bad in ["ipa-store://auth?code=abc&state=other", "ipa-store://auth?code=abc", "evil://auth?code=abc&state=\(login.state)",
                    "ipa-store://connect?code=abc&state=\(login.state)"] {
            #expect(throws: WebLogin.Failure.unexpectedAnswer) { try login.code(from: URL(string: bad)!) }
        }
        #expect(throws: WebLogin.Failure.refused) { try login.code(from: URL(string: "ipa-store://auth?error=login_failed&state=\(login.state)")!) }
    }
}

struct VersionOrderTests {
    @Test(arguments: [("2.10.0", "2.9.3"), ("1.0.1", "1.0"), ("1.0.1", "1.0-beta"), ("1.0-beta", "1.0-alpha"), ("10", "9")])
    func newer(_ a: String, _ b: String) {
        #expect(VersionOrder.compare(a, b) == .orderedDescending)
        #expect(VersionOrder.compare(b, a) == .orderedAscending)
    }

    @Test func sortsByVersionThenBuildThenId() {
        let v = [version("1.9", id: 1), version("1.10", build: "2", id: 2), version("1.10", build: "10", id: 3), version("1.10", build: "10", id: 4)]
        #expect(VersionOrder.newestFirst(v).map(\.id) == [4, 3, 2, 1])
        // a final release after its candidates, before its build number is known
        let final = version("1.10", build: nil, id: 9, status: .new)
        #expect(VersionOrder.newestFirst(v + [final]).first?.id == 9)
    }
}

struct InstallStatusTests {
    let other = RunningApp(bundleId: "app.ipa-store.client", version: "1.0", build: "5")

    func record(_ v: String?, id: Int? = 1, signed: String? = "2026-12-01T00:00:00Z") -> InstallRecord {
        InstallRecord(appId: 1, versionId: id, version: v, buildVersion: "1", signedAt: signed.map(date))
    }

    @Test func otherApps() {
        #expect(InstallStatus.of(app(), record: nil, running: other) == .notInstalled)
        #expect(InstallStatus.of(app(), record: record("1.0"), running: other) == .installed)
        #expect(InstallStatus.of(app(live: version("1.1", id: 2)), record: record("1.0"), running: other) == .update(from: "1.0"))
        #expect(InstallStatus.of(app(live: version("1.0", build: "2", id: 2)), record: record("1.0"), running: other) == .update(from: "1.0"))
        #expect(InstallStatus.of(app(), record: record(nil, id: nil, signed: nil), running: other) == .update(from: nil))
        // the admin went back to an older version: not an update
        #expect(InstallStatus.of(app(live: version("0.9", id: 2)), record: record("1.0"), running: other) == .installed)
        #expect(InstallStatus.of(app(live: version("1.0", signed: "2026-12-02T00:00:00Z")), record: record("1.0"), running: other) == .resigned)
    }

    @Test func itself() {
        func own(_ v: String, _ build: String, id: Int = 1, signed: String = "2026-12-01T00:00:00Z") -> StoreApp {
            app(bundle: "app.ipa-store.client", live: version(v, build: build, id: id, signed: signed))
        }
        // known for certain, without any record
        #expect(InstallStatus.of(own("1.0", "5"), record: nil, running: other) == .installed)
        #expect(InstallStatus.of(own("1.1", "6"), record: nil, running: other) == .update(from: "1.0"))
        // a record from tapping Update doesn't count until the new version really runs
        #expect(InstallStatus.of(own("1.1", "6", id: 2), record: record("1.1", id: 2), running: other) == .update(from: "1.0"))
        #expect(InstallStatus.of(own("1.0", "5", signed: "2026-12-03T00:00:00Z"), record: record("1.0"), running: other) == .resigned)
        // signed under another bundle ID it is still this app
        let renamed = app(bundle: "app.ipa-store.client", live: version("1.1", signedAs: "com.me.store"))
        #expect(InstallStatus.of(renamed, record: nil, running: RunningApp(bundleId: "com.me.store", version: "1.0", build: "1")) == .update(from: "1.0"))
    }
}

struct ThisDeviceTests {
    func device(_ id: Int, _ model: String, _ status: DeviceStatus = .approved) -> Device {
        Device(id: id, udid: "\(id)", name: "d\(id)", model: model, osVersion: "", iosVersion: nil, status: status, userId: 1,
               createdAt: .distantPast, userEmail: nil, claimEmail: nil)
    }

    func find(_ devices: [Device], chosen: Int? = nil) -> ThisDevice { ThisDevice(devices, model: "iPhone18,1", chosen: chosen) }

    @Test func foundByModel() {
        let phone = device(1, "iPhone18,1")
        #expect(find([phone, device(2, "iPad13,4"), device(3, "")]) == .known(phone))
        #expect(find([device(2, "iPad13,4")]) == .unlinked)
        #expect(find([device(1, "iPhone18,1", .pending)]) == .unlinked)
        // imported devices have no model
        #expect(find([device(2, "iPad13,4"), device(3, "")]) == .known(device(3, "")))
    }

    @Test func twoOfTheSameModelAreAskedAboutOnce() {
        let a = device(1, "iPhone18,1"), b = device(2, "iPhone18,1")
        #expect(find([a, b]) == .ambiguous([a, b]))
        #expect(find([a, b], chosen: 2) == .known(b))
        #expect(find([a, b], chosen: 9) == .ambiguous([a, b]))
    }
}

struct CatalogTests {
    let apps = [app("Zed", id: 1, category: .games, rating: 5), app("alpha", id: 2, category: .games, rating: 3), app("Mid", id: 3)]

    @Test func filtersSortsAndGroups() {
        #expect(Catalog.sort(apps, by: .name).map(\.id) == [2, 3, 1])
        #expect(Catalog.sort(apps, by: .rating).map(\.id) == [1, 2, 3])
        #expect(Catalog.filter(apps, query: " ALPHA ", category: .all).map(\.id) == [2])
        #expect(Catalog.filter(apps, query: "", category: .uncategorized).map(\.id) == [3])
        #expect(Catalog.categories(in: apps) == [.category(.games), .uncategorized])
    }

    @Test func installFilter() {
        let status: [Int: InstallStatus] = [1: .installed, 2: .notInstalled, 3: .update(from: "0.9")]
        let of = { (a: StoreApp) in status[a.id]! }
        #expect(InstallFilter.installed.apply(apps, status: of).map(\.id) == [3, 1])  // updates first
        #expect(InstallFilter.notInstalled.apply(apps, status: of).map(\.id) == [2])
        #expect(InstallFilter.all.apply(apps, status: of).map(\.id) == [1, 2, 3])
    }

    @Test func nextStepLooksAtTheNewestVersionOnly() {
        func step(_ v: AppVersion...) -> NextStep {
            NextStep(AdminApp(id: 1, bundleId: "b", name: "n", developer: nil, iconUrl: nil, description: nil, replacesApp: nil, category: nil,
                              sourceCategory: nil, categoryOverride: false, sourceIds: [nil], versions: v, signingBundleId: nil, resignNeeded: false))
        }
        let old = version("1.0", id: 1), new = version("1.1", id: 2, status: .new)
        #expect(step(old, new) == .sign(new))
        #expect(step(version("0.9", id: 3, status: .new), old) == .live(old))
        #expect(!step(version("1.2", status: .signing)).isActionable)
        #expect(step() == .none)
    }

    @Test func bundleIds() {
        #expect(BundleID.problem("") == nil && BundleID.problem(" com.example.app-2 ") == nil)
        #expect(BundleID.problem("app") != nil && BundleID.problem("com.ex ample") != nil && BundleID.problem("com..x") != nil)
    }
}

struct DecodingTests {
    @Test func unknownValuesDoNotBreakAnOlderApp() throws {
        let json = #"{"id":1,"bundle_id":"b","name":"n","developer":"","icon_url":null,"description":"","replaces_app":null,"category":"finance","rating":{"average":4.5,"count":2,"histogram":{"1":0,"5":2}},"new_field":{"x":1},"published_version":{"id":3,"app_id":1,"version":"1","build_version":null,"status":"archived","size":5000000000,"created_at":"2026-12-21T10:00:00Z","signed_at":null,"error":null,"notes":null,"released_at":null,"signed_bundle_id":null}}"#
        let a = try APIClient.decoder.decode(StoreApp.self, from: Data(json.utf8))
        #expect(a.category == .unknown && a.publishedVersion?.status == .unknown && a.publishedVersion?.size == 5_000_000_000)
        #expect(a.rating.histogram["5"] == 2)
        #expect(Catalog.categories(in: [a]) == [.category(.unknown)])
    }

    @Test func signingAlerts() {
        func expiry(_ days: Int?, warning: Bool = false, expired: Bool = false) -> SigningExpiry {
            SigningExpiry(expiresAt: nil, source: nil, manualExpiresAt: nil, daysLeft: days, warning: warning, expired: expired)
        }
        let s = SigningStatus(warnDays: 30, certificate: expiry(-1, warning: true, expired: true), profile: expiry(1, warning: true),
                              profilePresent: true, profileChanged: true, lastResignAt: nil)
        #expect(SigningAlert.all(s).map(\.id) == ["certificate", "profile", "changed"])
        #expect(SigningAlert.all(s)[1].text.contains("in 1 day."))
        var synced = s
        synced.pushCertificate = expiry(20, warning: true)
        #expect(SigningAlert.all(synced).map(\.id) == ["certificate", "profile", "push", "changed"])
    }
}
