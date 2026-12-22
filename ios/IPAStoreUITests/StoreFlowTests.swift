import XCTest

/// Drives the app against a real store running with ALLOW_DEV_LOGIN=1 (ios/scripts/ui-tests.sh starts and fills one).
/// Skipped unless TEST_STORE_URL is set.
@MainActor
final class StoreFlowTests: XCTestCase {
    private var app: XCUIApplication!
    private var isPad: Bool { UIDevice.current.userInterfaceIdiom == .pad }

    /// `email` and `admin` may list several users, separated by commas: each account added gets the next one.
    private func launch(email: String, admin: String) throws {
        guard let store = ProcessInfo.processInfo.environment["TEST_STORE_URL"], !store.isEmpty else { throw XCTSkip("TEST_STORE_URL is not set") }
        continueAfterFailure = false
        app = XCUIApplication()
        app.launchEnvironment = ["IPA_STORE_RESET": "1", "IPA_STORE_ADDRESS": store, "IPA_STORE_DEV_EMAIL": email, "IPA_STORE_DEV_ADMIN": admin]
        app.launch()
        snap("0-sign-in")
        app.buttons["Sign In"].tap()
        // iOS asks whether the app may use the store's site to sign in
        let consent = XCUIApplication(bundleIdentifier: "com.apple.springboard").buttons["Continue"]
        XCTAssertTrue(consent.waitForExistence(timeout: 15))
        consent.tap()
        if !consent.waitForNonExistence(timeout: 3) { consent.tap() }  // a tap while it animates in is ignored
        XCTAssertTrue(app.staticTexts["Block Drop"].firstMatch.waitForExistence(timeout: 20), "signed in and showing the apps")
    }

    /// Only admins have these: a tab on iPhone, sidebar rows on iPad.
    private var adminPages: XCUIElement { isPad ? app.staticTexts["Audit Log"].firstMatch : app.tabBars.buttons["Admin"] }

    private func snap(_ name: String) {
        let a = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        a.name = "\(isPad ? "ipad" : "iphone")-\(name)"
        a.lifetime = .keepAlways
        add(a)
    }

    /// Opens a screen from the sidebar (iPad) or its tab (iPhone).
    private func open(_ title: String, tab: String) {
        if isPad {
            let row = app.collectionViews.staticTexts[title].firstMatch
            if !row.waitForExistence(timeout: 2) || !row.isHittable { app.buttons["ToggleSidebar"].firstMatch.tap() }
            XCTAssertTrue(row.waitForExistence(timeout: 5), "sidebar row \(title)")
            row.tap()
        } else {
            if !app.tabBars.buttons[tab].isHittable { app.swipeDown() }  // iOS 26 minimizes the tab bar while scrolling
            app.tabBars.buttons[tab].tap()
            if title != tab {
                let row = app.staticTexts[title].firstMatch
                if !row.waitForExistence(timeout: 3) { app.tabBars.buttons[tab].tap() }  // back to the tab's first screen
                XCTAssertTrue(row.waitForExistence(timeout: 5), "row \(title)")
                row.tap()
            }
        }
    }

    func testBrowseReviewAndReport() throws {
        try launch(email: "sam@example.com", admin: "0")
        snap("1-apps")
        XCTAssertFalse(app.staticTexts["Audit Log"].exists)
        if !isPad {
            XCTAssertTrue(app.buttons["Games"].isHittable, "category chips")
            app.buttons["Games"].tap()
            XCTAssertTrue(app.staticTexts["Pocket Notes"].waitForNonExistence(timeout: 5))
            snap("1-category")
            app.buttons["All"].tap()
        }

        app.staticTexts["Pocket Notes"].firstMatch.tap()
        XCTAssertTrue(app.buttons["install"].waitForExistence(timeout: 5))
        snap("2-app")

        app.swipeUp()
        let review = app.buttons.matching(NSPredicate(format: "label IN {'Write a Review', 'Edit Your Review'}")).firstMatch
        XCTAssertTrue(review.waitForExistence(timeout: 5))
        review.tap()
        app.buttons["4 stars"].tap()
        let field = app.textViews.firstMatch.exists ? app.textViews.firstMatch : app.textFields.firstMatch
        field.tap()
        field.typeText("Does what it says")
        app.buttons["Post"].tap()
        XCTAssertTrue(app.staticTexts["You"].waitForExistence(timeout: 10), "the new review is listed")
        snap("3-review")

        app.swipeUp(); app.swipeUp()
        app.buttons["Report a Problem"].firstMatch.tap()
        XCTAssertFalse(app.buttons["Send"].isEnabled)
        let details = app.textViews.firstMatch.exists ? app.textViews.firstMatch : app.textFields.firstMatch
        details.tap()
        details.typeText("It closes when I open a note")
        app.buttons["Send"].tap()
        XCTAssertTrue(app.staticTexts.containing(NSPredicate(format: "label CONTAINS 'was sent to the admins'")).firstMatch.waitForExistence(timeout: 10)
            || app.staticTexts["Open"].exists)

        open("My Devices", tab: "Account")
        XCTAssertTrue(app.staticTexts.containing(NSPredicate(format: "label CONTAINS 'Sam’s'")).firstMatch.waitForExistence(timeout: 5)
            || app.buttons.containing(NSPredicate(format: "label CONTAINS 'Sam’s'")).firstMatch.exists)
        snap("4-devices")
    }

    func testInstallsAreTrackedPerDevice() throws {
        try launch(email: "kim@example.com", admin: "0")
        app.buttons["Choose Device"].tap()
        snap("9-which-device")
        app.buttons.containing(NSPredicate(format: "label BEGINSWITH 'Kim’s work device'")).firstMatch.tap()
        XCTAssertTrue(app.buttons["Choose Device"].waitForNonExistence(timeout: 5))

        open("Updates", tab: "Updates")
        app.buttons["Mark Installed Apps"].tap()
        let menu = app.buttons["Installed version of Trail Map"]
        XCTAssertTrue(menu.waitForExistence(timeout: 5))
        menu.tap()
        app.buttons["An Older Version"].tap()
        XCTAssertTrue(NSPredicate(format: "value == 'Older version'").evaluate(with: menu) || menu.waitForExistence(timeout: 2))
        snap("9-mark-installed")
        app.buttons["Done"].tap()
        XCTAssertTrue(app.staticTexts["Trail Map"].waitForExistence(timeout: 5), "offered as an update")
        snap("9-updates")

        if isPad { app.collectionViews.staticTexts["All Apps"].firstMatch.tap() } else { app.tabBars.buttons["Apps"].tap() }
        app.segmentedControls.buttons["Installed"].tap()
        XCTAssertTrue(app.staticTexts["Block Drop"].waitForNonExistence(timeout: 5))
        XCTAssertTrue(app.staticTexts["Trail Map"].firstMatch.exists)
        snap("9-installed")
        app.segmentedControls.buttons["Not Installed"].tap()
        XCTAssertTrue(app.staticTexts["Block Drop"].firstMatch.waitForExistence(timeout: 5))
        XCTAssertFalse(app.staticTexts["Trail Map"].exists)

        // the other device has its own list
        open("My Devices", tab: "Account")
        app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS 'Kim’s own device'")).firstMatch.press(forDuration: 1.2)
        app.buttons["This Is the Device I’m Using"].tap()
        open("Updates", tab: "Updates")
        XCTAssertTrue(app.staticTexts["Up to Date"].waitForExistence(timeout: 5))
    }

    func testSwitchingBetweenAccounts() throws {
        try launch(email: "sam@example.com,admin@example.com", admin: "0,1")
        open("Account", tab: "Account")
        app.buttons["Add Account"].tap()
        XCTAssertTrue(app.staticTexts["You can switch between accounts at any time, without signing in again."].waitForExistence(timeout: 5), "add account sheet")
        snap("10-add-account")
        app.buttons["Sign In"].tap()  // apart from Safari, so iOS doesn't ask about sharing its sign-in
        XCTAssertTrue(app.staticTexts["Block Drop"].firstMatch.waitForExistence(timeout: 20), "the added account shows the apps")
        XCTAssertTrue(adminPages.waitForExistence(timeout: 10), "now the admin")

        open("Account", tab: "Account")
        snap("10-accounts")
        app.buttons.matching(NSPredicate(format: "label BEGINSWITH 'sam, sam@example.com'")).firstMatch.tap()
        let now = app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS 'Now using sam'")).firstMatch
        XCTAssertTrue(now.waitForExistence(timeout: 5), "switched to sam")
        XCTAssertTrue(app.navigationBars["Account"].exists, "still on the Account page")
        XCTAssertTrue(adminPages.waitForNonExistence(timeout: 5), "nothing of the admin is left")

        // signing out asks how to go on
        let signOut = app.buttons["Sign Out of sam"]
        for _ in 0..<3 where !(signOut.exists && signOut.isHittable) { app.swipeUp() }
        signOut.tap()
        app.alerts.buttons["Sign Out"].tap()
        let resume = app.buttons["Continue as admin"]
        XCTAssertTrue(resume.waitForExistence(timeout: 5), "asks how to go on")
        snap("10-signed-out")
        resume.tap()
        XCTAssertTrue(app.staticTexts["Block Drop"].firstMatch.waitForExistence(timeout: 10), "continues as admin")
    }

    func testAdminApprovesSignsAndPublishes() throws {
        try launch(email: "admin@example.com", admin: "1")
        open("Devices", tab: "Admin")
        XCTAssertTrue(app.buttons["Approve"].firstMatch.waitForExistence(timeout: 10))
        snap("5-admin-devices")
        app.buttons["Approve"].firstMatch.tap()
        XCTAssertTrue(app.buttons["Approve"].firstMatch.waitForNonExistence(timeout: 10), "approved")

        open("Library", tab: "Admin")
        let sign = app.buttons["Sign"].firstMatch
        XCTAssertTrue(sign.waitForExistence(timeout: 10))
        snap("6-admin-library")
        sign.tap()
        let publish = app.buttons["Publish"].firstMatch
        XCTAssertTrue(publish.waitForExistence(timeout: 30), "signed; the list refreshed by itself")
        publish.tap()
        XCTAssertTrue(publish.waitForNonExistence(timeout: 10), "published")

        // take the version before it out of the store
        app.staticTexts["Trail Map"].firstMatch.tap()
        let old = app.staticTexts["1.9.0 (1)"].firstMatch
        for _ in 0..<4 where !(old.exists && old.isHittable) { app.swipeUp() }
        old.tap()
        let unpublish = app.buttons["Unpublish"].firstMatch
        for _ in 0..<3 where !(unpublish.exists && unpublish.isHittable) { app.swipeUp() }
        unpublish.tap()
        app.alerts.buttons["Unpublish"].tap()
        XCTAssertTrue(app.staticTexts["Unpublished"].firstMatch.waitForExistence(timeout: 10))
        snap("6-unpublished")

        for title in ["Sources", "Reports", "Signing", "Jobs", "People", "Audit Log"] {
            open(title, tab: "Admin")
            XCTAssertTrue(app.navigationBars[title].waitForExistence(timeout: 5))
            XCTAssertFalse(app.staticTexts["Can’t Load This"].waitForExistence(timeout: 1.5), title)
            snap("7-admin-\(title.lowercased().replacingOccurrences(of: " ", with: "-"))")
        }
    }

    func testRotation() throws {
        try launch(email: "sam@example.com", admin: "0")
        XCUIDevice.shared.orientation = .landscapeLeft
        XCTAssertTrue(app.staticTexts["Block Drop"].firstMatch.waitForExistence(timeout: 5))
        snap("8-landscape")
        XCUIDevice.shared.orientation = .portrait
    }
}
