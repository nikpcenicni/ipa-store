import Foundation

/// Which of the account's registered devices the app runs on. iOS doesn't tell an app its UDID, so it is found by the
/// hardware model, and the user is asked when that leaves a choice.
enum ThisDevice: Equatable, Sendable {
    case known(Device)
    case ambiguous([Device])
    /// None of the account's devices can be this one.
    case unlinked

    /// The same rules as the store's (docs/api-contract.md › Installs), plus the user's earlier choice.
    init(_ devices: [Device], model: String, chosen: Int?) {
        let approved = devices.filter { $0.status == .approved }
        let possible = approved.filter { $0.model == model }
        let candidates = possible.isEmpty ? approved.filter { $0.model.isEmpty } : possible
        if let pick = candidates.first(where: { $0.id == chosen }) ?? (candidates.count == 1 ? candidates[0] : nil) {
            self = .known(pick)
        } else {
            self = candidates.isEmpty ? .unlinked : .ambiguous(candidates)
        }
    }

    var device: Device? { if case .known(let d) = self { d } else { nil } }
}

enum Hardware {
    /// The model identifier Apple uses, such as `iPhone18,1`.
    static let model: String = {
        if let simulated = ProcessInfo.processInfo.environment["SIMULATOR_MODEL_IDENTIFIER"] { return simulated }
        var info = utsname()
        uname(&info)
        return withUnsafeBytes(of: &info.machine) { String(decoding: $0.prefix { $0 != 0 }, as: UTF8.self) }
    }()
}
