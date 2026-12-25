import SwiftUI

struct LibraryView: View {
    @EnvironmentObject private var model: AppModel
    @State private var path: [LibraryItem] = []

    var body: some View {
        NavigationStack(path: $path) {
            List {
                if let resume = model.library?.continueWatching.first {
                    Section("Продолжить просмотр") {
                        Button {
                            path.append(resume)
                        } label: {
                            titleRow(resume, subtitle: continueSubtitle(resume))
                        }
                        .buttonStyle(.borderless)
                    }
                }
                if let fresh = model.library?.newEpisodes, !fresh.isEmpty {
                    Section("Новые серии") {
                        ForEach(fresh) { item in
                            Button { path.append(item) } label: {
                                titleRow(item, subtitle: item.lastAvailableEpisodeNumber.map { "Серия \($0)" })
                            }
                            .buttonStyle(.borderless)
                        }
                    }
                }
                Section("Мои тайтлы") {
                    let titles = model.library?.allTitles ?? []
                    if titles.isEmpty {
                        Text("Пока здесь пусто.")
                            .foregroundStyle(.secondary)
                    }
                    ForEach(titles) { item in
                        Button { path.append(item) } label: {
                            titleRow(item, subtitle: progressSubtitle(item))
                        }
                        .buttonStyle(.borderless)
                    }
                }
            }
            .navigationTitle("Моё")
            .navigationDestination(for: LibraryItem.self) { item in
                TitleView(seriesId: item.seriesId)
            }
            .refreshable { await model.refreshLibrary() }
            .task { await model.refreshLibrary() }
            .overlay {
                if model.library == nil && model.errorMessage == nil {
                    ProgressView()
                }
            }
        }
    }

    private func titleRow(_ item: LibraryItem, subtitle: String?) -> some View {
        HStack(spacing: 12) {
            PosterView(urlString: model.resolvedPoster(item.posterUrl))
            VStack(alignment: .leading, spacing: 4) {
                Text(item.title).font(.headline).foregroundStyle(.primary)
                if let subtitle, !subtitle.isEmpty {
                    Text(subtitle).font(.subheadline).foregroundStyle(.secondary)
                }
            }
            Spacer()
        }
        .padding(.vertical, 4)
    }

    private func continueSubtitle(_ item: LibraryItem) -> String {
        let position = item.playback?.positionSeconds ?? 0
        if position > 0 {
            return "С \(clock(position))"
        }
        return "Продолжить"
    }

    private func progressSubtitle(_ item: LibraryItem) -> String {
        let watched = item.lastWatchedEpisodeNumber ?? "0"
        let available = item.lastAvailableEpisodeNumber ?? "?"
        return "\(watched) из \(available)"
    }

    private func clock(_ value: Double) -> String {
        let total = max(0, Int(value))
        return String(format: "%d:%02d", total / 60, total % 60)
    }
}
