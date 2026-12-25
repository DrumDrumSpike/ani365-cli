import Foundation
import UIKit
import MobileVLCKit

@MainActor
final class VLCPlayerController: NSObject, ObservableObject {
    @Published var isPlaying = false
    @Published var position: Double = 0
    @Published var duration: Double = 0
    @Published var subtitleTracks: [TrackOption] = []
    @Published var audioTracks: [TrackOption] = []
    @Published var selectedSubtitle: Int = -1
    @Published var selectedAudio: Int = -1
    @Published var ended = false

    let player = VLCMediaPlayer()
    private var timeObserver: Timer?
    private var pendingSeek: Double?

    struct TrackOption: Identifiable, Hashable {
        var id: Int
        var name: String
    }

    override init() {
        super.init()
        player.delegate = self
    }

    func attach(to view: UIView) {
        player.drawable = view
    }

    func play(url: URL, startAt: Double, subtitleFile: URL?) {
        ended = false
        pendingSeek = startAt > 1 ? startAt : nil
        let media: VLCMedia
        if url.isFileURL {
            media = VLCMedia(path: url.path)
        } else {
            media = VLCMedia(url: url)
        }
        media.addOption(":network-caching=1500")
        media.addOption(":sub-track=0")
        #if targetEnvironment(simulator)
        // MobileVLCKit 3.7.5 aborts in AURemoteIO on this iOS 27 simulator.
        media.addOption(":no-audio")
        #endif
        player.media = media
        player.play()
        if let subtitleFile {
            player.addPlaybackSlave(subtitleFile, type: .subtitle, enforce: true)
        }
        startClock()
    }

    func togglePlay() {
        if player.state == .ended || player.state == .stopped {
            ended = false
            player.play()
        } else if player.isPlaying {
            player.pause()
        } else {
            player.play()
        }
        isPlaying = player.isPlaying
    }

    func seek(to seconds: Double) {
        let clamped = max(0, seconds)
        player.time = VLCTime(int: Int32(clamped * 1000))
        position = clamped
    }

    func skip(_ delta: Double) {
        seek(to: position + delta)
    }

    func selectSubtitle(_ id: Int) {
        player.currentVideoSubTitleIndex = Int32(id)
        selectedSubtitle = id
    }

    func selectAudio(_ id: Int) {
        player.currentAudioTrackIndex = Int32(id)
        selectedAudio = id
    }

    func stop() {
        timeObserver?.invalidate()
        timeObserver = nil
        player.stop()
        isPlaying = false
    }

    private func startClock() {
        timeObserver?.invalidate()
        timeObserver = Timer.scheduledTimer(withTimeInterval: 0.5, repeats: true) { [weak self] _ in
            Task { @MainActor in self?.tick() }
        }
    }

    private func tick() {
        isPlaying = player.isPlaying
        position = Double(player.time.intValue) / 1000
        if let length = player.media?.length.intValue, length > 0 {
            duration = Double(length) / 1000
        }
        refreshTracks()
        if player.currentVideoSubTitleIndex <= 0, let first = subtitleTracks.first(where: { $0.id > 0 }) {
            selectSubtitle(first.id)
        }
        if let startAt = pendingSeek, duration > 0 {
            self.pendingSeek = nil
            seek(to: startAt)
        }
        if duration > 0, position >= duration - 0.4, !player.isPlaying {
            ended = true
        }
    }

    private func refreshTracks() {
        let subIndexes = (player.videoSubTitlesIndexes as? [NSNumber]) ?? []
        let subNames = (player.videoSubTitlesNames as? [String]) ?? []
        subtitleTracks = zip(subIndexes, subNames).map { TrackOption(id: $0.0.intValue, name: $0.1) }
        selectedSubtitle = Int(player.currentVideoSubTitleIndex)
        let audioIndexes = (player.audioTrackIndexes as? [NSNumber]) ?? []
        let audioNames = (player.audioTrackNames as? [String]) ?? []
        audioTracks = zip(audioIndexes, audioNames).map { TrackOption(id: $0.0.intValue, name: $0.1) }
        selectedAudio = Int(player.currentAudioTrackIndex)
    }
}

extension VLCPlayerController: VLCMediaPlayerDelegate {
    nonisolated func mediaPlayerStateChanged(_ aNotification: Notification) {
        Task { @MainActor in
            self.isPlaying = self.player.isPlaying
            if self.player.state == .ended {
                self.ended = true
            }
        }
    }
}
