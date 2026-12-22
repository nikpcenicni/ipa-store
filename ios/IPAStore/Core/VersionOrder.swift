import Foundation

/// The store's version ordering (docs/api-contract.md › Version ordering): numeric parts compare as numbers.
enum VersionOrder {
    private enum Part: Comparable {
        case text(String), number(Int)  // text sorts below a number: 1.0-beta < 1.0.1
    }

    private static func parts(_ s: String?) -> [Part] {
        (s ?? "").split { ".-+_ ".contains($0) }.map { p in
            p.allSatisfy { $0.isASCII && $0.isNumber } ? Int(p).map(Part.number) ?? .text(String(p)) : .text(p.lowercased())
        }
    }

    static func compare(_ a: String?, _ b: String?) -> ComparisonResult {
        let x = parts(a), y = parts(b)
        for (l, r) in zip(x, y) where l != r { return l < r ? .orderedAscending : .orderedDescending }
        return x.count == y.count ? .orderedSame : x.count < y.count ? .orderedAscending : .orderedDescending
    }

    private static func isUndownloaded(_ v: AppVersion) -> Bool { v.sha256 == nil && (v.buildVersion ?? "").isEmpty }

    static func newestFirst(_ versions: [AppVersion]) -> [AppVersion] {
        versions.sorted { a, b in
            let number = compare(a.version, b.version)
            if number != .orderedSame { return number == .orderedDescending }
            // a release that wasn't downloaded yet has no build number, and counts as newer than the builds already here
            let unknown = (isUndownloaded(a), isUndownloaded(b))
            if unknown.0 != unknown.1 { return unknown.0 }
            let build = compare(a.buildVersion, b.buildVersion)
            return build == .orderedSame ? a.id > b.id : build == .orderedDescending
        }
    }
}
