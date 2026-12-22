import SwiftUI

struct Banner: View {
    enum Kind { case info, warning, error }
    private let kind: Kind
    private let title: String?
    private let text: String

    init(_ kind: Kind, title: String? = nil, _ text: String) {
        self.kind = kind
        self.title = title
        self.text = text
    }

    private var color: Color { switch kind { case .info: .accentColor; case .warning: .orange; case .error: .red } }
    private var symbol: String {
        switch kind { case .info: "info.circle.fill"; case .warning: "exclamationmark.triangle.fill"; case .error: "xmark.octagon.fill" }
    }

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 10) {
            Image(systemName: symbol).foregroundStyle(color).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 4) {
                if let title { Text(title).font(.subheadline.weight(.semibold)) }
                Text(text).font(.subheadline)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .padding(14)
        .background(color.opacity(0.12), in: .rect(cornerRadius: 12))
        .accessibilityElement(children: .combine)
    }
}

struct StatusBadge: View {
    let text: String
    let color: Color

    init(_ text: String, _ color: Color) { self.text = text; self.color = color }

    init(_ s: DeviceStatus) {
        switch s {
        case .approved: self.init("Approved", .green)
        case .pending: self.init("Pending", .orange)
        case .rejected: self.init("Rejected", .red)
        case .disabled: self.init("Disabled", .gray)
        case .unknown: self.init("Unknown", .gray)
        }
    }

    init(_ s: VersionStatus) {
        switch s {
        case .new: self.init("New", .blue)
        case .downloading: self.init("Downloading", .orange)
        case .signing: self.init("Signing", .orange)
        case .signed: self.init("Signed", .purple)
        case .published: self.init("Live", .green)
        case .superseded: self.init("Superseded", .gray)
        case .unpublished: self.init("Unpublished", .gray)
        case .failed: self.init("Failed", .red)
        case .unknown: self.init("Unknown", .gray)
        }
    }

    init(_ s: JobStatus) {
        switch s {
        case .queued: self.init("Queued", .gray)
        case .running: self.init("Running", .orange)
        case .succeeded: self.init("Succeeded", .green)
        case .failed: self.init("Failed", .red)
        case .unknown: self.init("Unknown", .gray)
        }
    }

    init(_ s: ReportStatus) { self.init(s == .open ? "Open" : "Resolved", s == .open ? .orange : .green) }

    var body: some View {
        HStack(spacing: 5) {
            Circle().fill(color).frame(width: 7, height: 7)
            Text(text).foregroundStyle(.primary)
        }
        .font(.caption.weight(.medium)).lineLimit(1).fixedSize()
        .padding(.horizontal, 8).padding(.vertical, 4)
        .background(color.opacity(0.15), in: .capsule)
        .accessibilityElement(children: .combine)
    }
}

struct Stars: View {
    let value: Double?
    var font: Font = .caption

    var body: some View {
        HStack(spacing: 1) {
            ForEach(1...5, id: \.self) { i in
                let v = (value ?? 0) - Double(i)
                Image(systemName: v >= -0.25 ? "star.fill" : v >= -0.75 ? "star.leadinghalf.filled" : "star")
            }
        }
        .font(font).foregroundStyle(value == nil ? Color.secondary : .orange)
        .accessibilityElement()
        .accessibilityLabel(value.map { "\($0.formatted(.number.precision(.fractionLength(0...1)))) out of 5 stars" } ?? "Not rated")
    }
}

struct StarPicker: View {
    @Binding var rating: Int

    var body: some View {
        HStack(spacing: 4) {
            ForEach(1...5, id: \.self) { i in
                Button { rating = i } label: {
                    Image(systemName: i <= rating ? "star.fill" : "star").font(.title2).foregroundStyle(.orange).frame(width: 44, height: 44)
                }
                .buttonStyle(.plain)
                .accessibilityLabel("\(i) star\(i == 1 ? "" : "s")")
                .accessibilityAddTraits(i == rating ? .isSelected : [])
            }
        }
    }
}

/// A button that runs an async action, once at a time.
struct AsyncButton<Label: View>: View {
    var role: ButtonRole?
    let action: () async -> Void
    @ViewBuilder let label: Label
    @State private var running = false

    var body: some View {
        Button(role: role) {
            running = true
            Task { await action(); running = false }
        } label: {
            label.opacity(running ? 0 : 1).overlay { if running { ProgressView() } }
        }
        .disabled(running)
    }
}

extension AsyncButton where Label == Text {
    init(_ title: String, role: ButtonRole? = nil, action: @escaping () async -> Void) {
        self.init(role: role, action: action) { Text(title) }
    }
}

struct NoticeToast: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        ZStack {
            if let n = model.notice, n.kind == .success {
                Label(n.text, systemImage: "checkmark.circle.fill")
                    .font(.subheadline)
                    .padding(.horizontal, 18).padding(.vertical, 12)
                    .floatingSurface(in: .rect(cornerRadius: 22))
                    .padding(.horizontal, 20).padding(.bottom, 64)
                    .frame(maxWidth: 560)
                    .transition(.move(edge: .bottom).combined(with: .opacity))
                    .onTapGesture { model.notice = nil }
                    .task(id: n.id) {
                        AccessibilityNotification.Announcement(n.text).post()
                        try? await Task.sleep(for: .seconds(max(4, Double(n.text.count) / 14)))  // long enough to read
                        if !Task.isCancelled, model.notice?.id == n.id { model.notice = nil }
                    }
            }
        }
        .animation(.spring(duration: 0.3), value: model.notice?.id)
    }
}

/// Loading, error and empty states for a screen whose data is optional until it arrives.
struct LoadStateOverlay: ViewModifier {
    let isLoaded: Bool
    let error: String?
    let retry: () async -> Void

    func body(content: Content) -> some View {
        content.overlay {
            if !isLoaded {
                if let error {
                    ContentUnavailableView {
                        Label("Can’t Load This", systemImage: "wifi.exclamationmark")
                    } description: { Text(error) } actions: {
                        AsyncButton("Try Again", action: retry).buttonStyle(.bordered)
                    }
                } else {
                    ProgressView().controlSize(.large)
                }
            }
        }
    }
}

extension View {
    func loadState(_ isLoaded: Bool, error: String?, retry: @escaping () async -> Void) -> some View {
        modifier(LoadStateOverlay(isLoaded: isLoaded, error: error, retry: retry))
    }
}

/// Asks for one line of text.
struct TextPrompt: Identifiable {
    let id = UUID()
    let title: String
    var message = ""
    var placeholder = ""
    var initial = ""
    var action = "Save"
    var keyboard: UIKeyboardType = .default
    let submit: (String) async -> Void
}

private struct TextPromptModifier: ViewModifier {
    @Binding var prompt: TextPrompt?
    @State private var text = ""

    func body(content: Content) -> some View {
        content
            .onChange(of: prompt?.id) { text = prompt?.initial ?? text }
            .alert(prompt?.title ?? "", isPresented: Binding { prompt != nil } set: { if !$0 { prompt = nil } }, presenting: prompt) { p in
                TextField(p.placeholder, text: $text).keyboardType(p.keyboard)
                    .textInputAutocapitalization(p.keyboard == .emailAddress ? .never : .words)
                    .autocorrectionDisabled()
                Button("Cancel", role: .cancel) {}
                Button(p.action) { let value = text; Task { await p.submit(value) } }
            } message: { Text($0.message) }
    }
}

/// Asks before something with consequences.
struct Confirmation: Identifiable {
    let id = UUID()
    let title: String
    let message: String
    let action: String
    var destructive = true
    let run: () async -> Void
}

private struct ConfirmationModifier: ViewModifier {
    @Binding var item: Confirmation?

    func body(content: Content) -> some View {
        content.alert(item?.title ?? "", isPresented: Binding { item != nil } set: { if !$0 { item = nil } }, presenting: item) { c in
            Button("Cancel", role: .cancel) {}
            Button(c.action, role: c.destructive ? .destructive : nil) { Task { await c.run() } }
        } message: { Text($0.message) }
    }
}

extension View {
    func textPrompt(_ prompt: Binding<TextPrompt?>) -> some View { modifier(TextPromptModifier(prompt: prompt)) }
    func confirmation(_ item: Binding<Confirmation?>) -> some View { modifier(ConfirmationModifier(item: item)) }
}

extension Date {
    var short: String { formatted(date: .abbreviated, time: .omitted) }
    var full: String { formatted(date: .abbreviated, time: .shortened) }
}

extension Int64 {
    var fileSize: String { formatted(.byteCount(style: .file)) }
}
