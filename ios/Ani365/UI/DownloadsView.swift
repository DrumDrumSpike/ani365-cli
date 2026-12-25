import SwiftUI

struct DownloadsView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        NavigationStack {
            List {
                Section {
                    Text("Занято: \(byteString(model.downloads.usedBytes))")
                        .foregroundStyle(.secondary)
                }
                let items = model.downloads.items(for: model.userId)
                if items.isEmpty {
                    Text("Нет загрузок.").foregroundStyle(.secondary)
                }
                ForEach(items) { item in
                    VStack(alignment: .leading, spacing: 8) {
                        Text(item.seriesTitle).font(.headline)
                        Text("Серия \(item.episodeNumber) · \(item.quality)p")
                            .font(.subheadline)
                            .foregroundStyle(.secondary)
                        Text(statusText(item))
                            .font(.footnote)
                        if item.phase == .downloading {
                            ProgressView(value: item.progress)
                        }
                        HStack {
                            if item.phase == .completed, let url = model.downloads.fileURL(for: item) {
                                Button("Смотреть") {
                                    model.playerRequest = PlaybackRequest(
                                        seriesId: item.seriesId,
                                        episodeId: item.episodeId,
                                        translationId: item.translationId,
                                        quality: item.quality,
                                        title: "\(item.seriesTitle) · серия \(item.episodeNumber)",
                                        startAt: model.localResume(seriesId: item.seriesId, episodeId: item.episodeId),
                                        nextEpisodeId: nil,
                                        offlinePath: url.path
                                    )
                                }
                                .accessibilityIdentifier("play-download")
                                ShareLink(item: url) {
                                    Text("Открыть в VLC")
                                }
                            }
                            if item.isActive {
                                Button("Отменить", role: .destructive) {
                                    Task { await model.downloads.cancel(item.id) }
                                }
                            }
                            if item.phase == .failed {
                                Button("Повторить") {
                                    Task { await model.downloads.retry(item.id) }
                                }
                            }
                            if item.phase == .completed || item.phase == .failed || item.phase == .cancelled {
                                Button("Удалить", role: .destructive) {
                                    model.downloads.delete(item.id)
                                }
                            }
                        }
                        .buttonStyle(.borderless)
                    }
                    .padding(.vertical, 4)
                }
            }
            .navigationTitle("Загрузки")
        }
    }

    private func statusText(_ item: LocalDownload) -> String {
        switch item.phase {
        case .queued: return "В очереди"
        case .waitingForServer: return "Сервер готовит файл"
        case .requestingTicket: return "Получаем ссылку"
        case .downloading: return "Скачивается \(Int(item.progress * 100))%"
        case .paused: return "Пауза"
        case .completed: return "Скачано"
        case .failed: return item.errorMessage ?? "Ошибка"
        case .cancelled: return "Отменено"
        }
    }

    private func byteString(_ value: Int64) -> String {
        ByteCountFormatter.string(fromByteCount: value, countStyle: .file)
    }
}
