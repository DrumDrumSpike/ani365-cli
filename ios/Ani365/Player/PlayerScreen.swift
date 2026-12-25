import SwiftUI
import UIKit

struct PlayerScreen: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.dismiss) private var dismiss
    let request: PlaybackRequest

    @StateObject private var controller = VLCPlayerController()
    @State private var showControls = true
    @State private var scrubbing = false
    @State private var scrubValue: Double = 0
    @State private var errorText: String?
    @State private var drawableReady = false

    var body: some View {
        ZStack {
            Color.black.ignoresSafeArea()
            VLCDrawable { view in
                controller.attach(to: view)
                // Layout and updateUIView run inside a view update; flipping state there is undefined.
                if !drawableReady {
                    DispatchQueue.main.async { drawableReady = true }
                }
            }
            .ignoresSafeArea()
            .onTapGesture { showControls.toggle() }

            if showControls {
                controls
            }
        }
        .statusBarHidden(true)
        .task(id: drawableReady) {
            if drawableReady { await start() }
        }
        .onDisappear {
            Task { await model.saveProgress(from: controller, request: request, ended: controller.ended) }
            controller.stop()
        }
        .onChange(of: controller.ended) { _, ended in
            if ended {
                Task { await model.saveProgress(from: controller, request: request, ended: true) }
            }
        }
        .alert("Не удалось открыть серию", isPresented: Binding(
            get: { errorText != nil },
            set: { if !$0 { errorText = nil } }
        )) {
            Button("Закрыть") { dismiss() }
        } message: {
            Text(errorText ?? "")
        }
    }

    private var controls: some View {
        VStack {
            HStack {
                Button("Закрыть") {
                    Task {
                        await model.saveProgress(from: controller, request: request, ended: false)
                        dismiss()
                    }
                }
                .foregroundStyle(.white)
                Spacer()
                Text(request.title)
                    .font(.headline)
                    .foregroundStyle(.white)
                    .lineLimit(1)
                Spacer()
                Menu("Дорожки") {
                    Section("Субтитры") {
                        Button("Выключить") { controller.selectSubtitle(-1) }
                        ForEach(controller.subtitleTracks) { track in
                            Button(track.name) { controller.selectSubtitle(track.id) }
                        }
                    }
                    Section("Аудио") {
                        ForEach(controller.audioTracks) { track in
                            Button(track.name) { controller.selectAudio(track.id) }
                        }
                    }
                }
                .foregroundStyle(.white)
            }
            .padding()
            Spacer()
            HStack(spacing: 28) {
                Button { controller.skip(-10) } label: {
                    Image(systemName: "gobackward.10").font(.title)
                }
                Button { controller.togglePlay() } label: {
                    Image(systemName: controller.isPlaying ? "pause.fill" : "play.fill").font(.largeTitle)
                }
                Button { controller.skip(10) } label: {
                    Image(systemName: "goforward.10").font(.title)
                }
            }
            .foregroundStyle(.white)
            Slider(
                value: Binding(
                    get: { scrubbing ? scrubValue : controller.position },
                    set: { scrubValue = $0 }
                ),
                in: 0...max(controller.duration, 1),
                onEditingChanged: { editing in
                    scrubbing = editing
                    if !editing { controller.seek(to: scrubValue) }
                }
            )
            .padding(.horizontal)
            HStack {
                Text(clock(controller.position))
                Spacer()
                Text(clock(controller.duration))
            }
            .font(.caption.monospacedDigit())
            .foregroundStyle(.white)
            .padding(.horizontal)
            if request.nextEpisodeId != nil {
                Button("Следующая серия") {
                    Task { await model.playNext(after: request) }
                }
                .buttonStyle(.borderedProminent)
                .padding(.bottom)
            }
        }
        .padding(.bottom, 12)
        .background(
            LinearGradient(colors: [.black.opacity(0.7), .clear, .black.opacity(0.75)], startPoint: .top, endPoint: .bottom)
                .ignoresSafeArea()
        )
    }

    private func start() async {
        do {
            let source = try await model.resolvePlayback(request)
            controller.play(url: source.url, startAt: source.startAt, subtitleFile: source.subtitleFile)
            model.beginProgressPump(controller: controller, request: request)
        } catch {
            errorText = (error as? APIClientError)?.userMessage ?? "Файл недоступен."
        }
    }

    private func clock(_ value: Double) -> String {
        let total = max(0, Int(value))
        return String(format: "%d:%02d", total / 60, total % 60)
    }
}

struct PlaybackRequest: Identifiable, Equatable {
    var id: String { "\(seriesId)-\(episodeId)-\(offlinePath ?? "online")" }
    var seriesId: Int
    var episodeId: Int
    var translationId: Int?
    var quality: Int?
    var title: String
    var startAt: Double
    var nextEpisodeId: Int?
    var offlinePath: String?
}

struct ResolvedPlayback {
    var url: URL
    var startAt: Double
    var subtitleFile: URL?
}

struct VLCDrawable: UIViewRepresentable {
    var onReady: (UIView) -> Void

    func makeUIView(context: Context) -> VLCVideoView {
        let view = VLCVideoView()
        view.backgroundColor = .black
        view.onLayout = onReady
        return view
    }

    func updateUIView(_ uiView: VLCVideoView, context: Context) {
        uiView.onLayout = onReady
        if uiView.bounds.width > 1, uiView.bounds.height > 1 {
            onReady(uiView)
        }
    }
}

final class VLCVideoView: UIView {
    var onLayout: ((UIView) -> Void)?

    override func layoutSubviews() {
        super.layoutSubviews()
        if bounds.width > 1, bounds.height > 1 {
            onLayout?(self)
        }
    }
}
