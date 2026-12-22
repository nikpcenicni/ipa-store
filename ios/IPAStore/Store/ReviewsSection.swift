import SwiftUI

struct ReviewsSection: View {
    let app: StoreApp
    @Environment(AppModel.self) private var model
    @Environment(AdminModel.self) private var admin
    @State private var list: ReviewList?
    @State private var error: String?
    @State private var writing = false
    @State private var confirming: Confirmation?

    var body: some View {
        DetailSection("Ratings & Reviews") {
            if let list {
                summary(list.summary)
                Button(list.mine == nil ? "Write a Review" : "Edit Your Review", systemImage: "square.and.pencil") { writing = true }.buttonStyle(.bordered)
                if list.reviews.isEmpty { Text("No reviews yet.").font(.subheadline).foregroundStyle(.secondary) }
                ForEach(list.reviews) { row($0) }
            } else if let error {
                Text(error).font(.subheadline).foregroundStyle(.secondary)
                AsyncButton("Try Again") { await load() }
            } else {
                ProgressView()
            }
        }
        .task(id: app.id) { await load() }
        .sheet(isPresented: $writing) {
            ReviewSheet(app: app, mine: list?.mine) { await changed() }
        }
        .confirmation($confirming)
    }

    private func load() async {
        do {
            list = try await model.request { try await $0.get("/api/apps/\(app.id)/reviews") }
            error = nil
        } catch is CancellationError {
        } catch { self.error = error.localizedDescription }
    }

    private func changed() async {
        await load()
        await model.reload(app: app.id)
    }

    private func summary(_ s: RatingSummary) -> some View {
        HStack(spacing: 24) {
            VStack(spacing: 4) {
                Text(s.average.map { $0.formatted(.number.precision(.fractionLength(1))) } ?? "–")
                    .font(.system(.largeTitle, design: .rounded, weight: .bold))
                Stars(value: s.average)
                Text("\(s.count) rating\(s.count == 1 ? "" : "s")").font(.caption).foregroundStyle(.secondary)
            }
            VStack(spacing: 4) {
                ForEach([5, 4, 3, 2, 1], id: \.self) { n in
                    HStack(spacing: 8) {
                        Text("\(n)").font(.caption2.monospacedDigit()).foregroundStyle(.secondary)
                        ProgressView(value: Double(s.histogram["\(n)"] ?? 0), total: Double(max(s.count, 1))).tint(.secondary)
                    }
                }
            }
            .accessibilityHidden(true)
        }
    }

    private func row(_ r: Review) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text(r.mine ? "You" : r.author).font(.subheadline.weight(.semibold))
                Spacer()
                Text(r.updatedAt.short).font(.caption).foregroundStyle(.secondary)
                if r.mine || model.me?.isAdmin == true {
                    Menu("Review actions", systemImage: "ellipsis") {
                        if r.mine { Button("Edit", systemImage: "pencil") { writing = true } }
                        Button(r.mine ? "Delete" : "Remove Review", systemImage: "trash", role: .destructive) { confirmDelete(r) }
                    }
                    .labelStyle(.iconOnly)
                }
            }
            HStack(spacing: 6) {
                Stars(value: Double(r.rating))
                if let v = r.version { Text("version \(v)").font(.caption).foregroundStyle(.secondary) }
            }
            if let text = r.text, !text.isEmpty { Text(text).font(.subheadline) }
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color(.secondarySystemBackground), in: .rect(cornerRadius: 14))
    }

    private func confirmDelete(_ r: Review) {
        confirming = Confirmation(title: r.mine ? "Delete your review?" : "Remove \(r.author)’s review?", message: "This can’t be undone.",
                                  action: r.mine ? "Delete" : "Remove") {
            await model.act {
                if r.mine {
                    try await model.request { try await $0.perform("DELETE", "/api/apps/\(app.id)/review") }
                } else {
                    try await admin.delete(r)
                }
                await changed()
                return nil
            }
        }
    }
}

private struct ReviewSheet: View {
    let app: StoreApp
    let mine: Review?
    let saved: () async -> Void
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var rating = 0
    @State private var text = ""
    @State private var error: String?

    var body: some View {
        NavigationStack {
            Form {
                Section { StarPicker(rating: $rating).frame(maxWidth: .infinity) }
                Section {
                    TextField("What do you like, or what could be better?", text: $text, axis: .vertical).lineLimit(5...12)
                } header: { Text("Review (optional)") } footer: {
                    Text(error ?? "Shown with your name to everyone who uses this store.").foregroundStyle(error == nil ? Color.secondary : .red)
                }
            }
            .navigationTitle(app.name).navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    AsyncButton(mine == nil ? "Post" : "Save") { await save() }.disabled(rating == 0 || text.count > 2000)
                }
            }
        }
        .onAppear { rating = mine?.rating ?? 0; text = mine?.text ?? "" }
    }

    private func save() async {
        do {
            let _: Review = try await model.request {
                try await $0.send("PUT", "/api/apps/\(app.id)/review", body: ["rating": .int(rating), "text": JSONValue(orNull: text)])
            }
            await saved()
            dismiss()
        } catch { self.error = error.localizedDescription }
    }
}
