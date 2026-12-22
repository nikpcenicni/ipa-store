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

    static func newestFirst(_ versions: [AppVersion]) -> [AppVersion] {
        versions.sorted { a, b in
            for r in [compare(a.version, b.version), compare(a.buildVersion, b.buildVersion)] where r != .orderedSame {
                return r == .orderedDescending
            }
            return a.id > b.id
        }
    }
}
