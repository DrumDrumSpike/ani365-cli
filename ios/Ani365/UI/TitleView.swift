import SwiftUI

struct TitleView: View {
    @EnvironmentObject private var model: AppModel
    let seriesId: Int

    @State private var selectedEpisode: Episode?
    @State private var groups: [TranslationGroup] = []
    @State private var translationId: Int?
    @State private var qualities: [Int] = []
    @State private var quality: Int?
    @State private var note: String?
    @State private var loadingChoice = false

    var body: some View {
        List {
            if let detail = model.selectedTitle, detail.item.seriesId == seriesId {
                Section {
                    HStack(alignment: .top, spacing: 16) {
                        PosterView(urlString: model.resolvedPoster(detail.item.posterUrl), width: 72, height: 108)
                        VStack(alignment: .leading, spacing: 6) {
                            Text(detail.item.title)
                                .font(.title2.bold())
                                .fixedSize(horizontal: false, vertical: true)
                            Text(meta(detail.item)).foregroundStyle(.secondary)
                            if let playback = detail.playback, let studio = playback.preferenceStudio {
                                Text("Сохранено: \(studio)\(playback.preferenceQuality.map { " · \($0)p" } ?? "")")
                                    .font(.footnote)
                                    .foregroundStyle(.secondary)
                            }
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                    }
                }
                Section("Серии") {
                    ForEach(detail.episodes) { episode in
                        Button {
                            Task { await choose(episode) }
                        } label: {
                            HStack {
                                VStack(alignment: .leading) {
                                    Text("Серия \(episode.number)")
                                        .foregroundStyle(.primary)
                                    if !episode.title.isEmpty {
                                        Text(episode.title).font(.footnote).foregroundStyle(.secondary)
                                    }
                                }
                                Spacer()
                                if episode.watched {
                                    Image(systemName: "checkmark.circle.fill").foregroundStyle(.secondary)
                                } else if detail.playback?.episodeId == episode.id {
                                    Image(systemName: "play.circle.fill")
                                }
                                if model.downloads.completedFile(seriesId: seriesId, episodeId: episode.id, userId: model.userId) != nil {
                                    Image(systemName: "arrow.down.circle.fill").foregroundStyle(.green)
                                }
                            }
                        }
                        .buttonStyle(.borderless)
                    }
                }
                if let episode = selectedEpisode {
                    Section("Перевод и качество") {
                        if loadingChoice { ProgressView() }
                        if let note { Text(note).font(.footnote).foregroundStyle(.secondary) }
                        Picker("Студия / субтитры", selection: $translationId) {
                            Text("Не выбрано").tag(Optional<Int>.none)
                            ForEach(groups) { group in
                                ForEach(group.items) { item in
                                    Text("\(group.label): \(item.label)").tag(Optional(item.id))
                                }
                            }
                        }
                        .onChange(of: translationId) { _, newValue in
                            Task { await loadQualities(translationId: newValue) }
                        }
                        Picker("Качество", selection: $quality) {
                            Text("Не выбрано").tag(Optional<Int>.none)
                            ForEach(qualities, id: \.self) { value in
                                Text("\(value)p").tag(Optional(value))
                            }
                        }
                        Button("Смотреть") {
                            play(episode)
                        }
                        .disabled(!canAct(episode))
                        .accessibilityIdentifier("play-episode")
                        Button("Скачать") {
                            Task { await download(episode) }
                        }
                        .disabled(translationId == nil || quality == nil)
                        .accessibilityIdentifier("download-episode")
                    }
                }
            } else {
                ProgressView()
            }
        }
        .navigationTitle("Тайтл")
        .navigationBarTitleDisplayMode(.inline)
        .safeAreaPadding(.bottom, 36)
        .contentMargins(.bottom, 24, for: .scrollContent)
        .task {
            await model.openTitle(seriesId)
            if let detail = model.selectedTitle {
                let focus = detail.episodes.first(where: { $0.id == detail.nextEpisodeId }) ?? detail.episodes.first
                if let focus { await choose(focus) }
            }
        }
    }

    private func meta(_ item: LibraryItem) -> String {
        [item.year.map(String.init), item.seriesType].compactMap { $0 }.joined(separator: " · ")
    }

    private func canAct(_ episode: Episode) -> Bool {
        if model.downloads.completedFile(seriesId: seriesId, episodeId: episode.id, userId: model.userId) != nil {
            return true
        }
        return translationId != nil && quality != nil
    }

    private func choose(_ episode: Episode) async {
        selectedEpisode = episode
        loadingChoice = true
        note = nil
        defer { loadingChoice = false }
        do {
            let continuation = try await model.api.continuation(seriesId: seriesId, episodeId: episode.id)
            let translations = try await model.api.translations(episodeId: episode.id, seriesId: seriesId)
            groups = translations.groups
            if continuation.matched {
                translationId = continuation.translationId
                quality = continuation.quality
                if continuation.steppedDown == true, let saved = continuation.savedQuality, let actual = continuation.quality {
                    note = "\(saved)p нет, будет \(actual)p"
                }
            } else {
                translationId = groups.first?.items.first?.id
                if let reason = continuation.reason, !reason.isEmpty { note = reason }
            }
            await loadQualities(translationId: translationId)
        } catch {
            if model.downloads.completedFile(seriesId: seriesId, episodeId: episode.id, userId: model.userId) != nil {
                note = "Сеть недоступна. Можно открыть скачанный файл."
            } else {
                note = (error as? APIClientError)?.userMessage ?? "Не удалось загрузить переводы."
            }
        }
    }

    private func loadQualities(translationId: Int?) async {
        guard let translationId else {
            qualities = []
            return
        }
        do {
            let response = try await model.api.qualities(translationId: translationId, seriesId: seriesId)
            qualities = response.items
            if let quality, !qualities.contains(quality) {
                self.quality = qualities.last
            } else if quality == nil {
                quality = qualities.last
            }
        } catch {
            qualities = quality.map { [$0] } ?? []
        }
    }

    private func play(_ episode: Episode) {
        let start = model.resumePosition(for: episode, playback: model.selectedTitle?.playback)
        let offline = translationId == nil || quality == nil
        model.playEpisode(episode, translationId: translationId, quality: quality, startAt: start, offline: offline)
    }

    private func download(_ episode: Episode) async {
        guard let translationId, let quality, let title = model.selectedTitle else { return }
        await model.downloads.enqueue(
            seriesId: seriesId,
            episodeId: episode.id,
            episodeNumber: episode.number,
            seriesTitle: title.item.title,
            translationId: translationId,
            quality: quality
        )
    }
}
