import AVFoundation
import Darwin
import Foundation

// Play one file on the default output device and record only this player's
// mixer. The recording provides evidence for a separate speech comparison.
struct Failure: LocalizedError {
    let errorDescription: String?
    init(_ message: String) { errorDescription = message }
}

func observe(_ source: URL, _ destination: URL) throws {
    let input = try AVAudioFile(forReading: source)
    let seconds = Double(input.length) / input.processingFormat.sampleRate
    guard seconds.isFinite, seconds > 0, seconds <= 1800 else {
        throw Failure("Expected up to 30 minutes of playable audio")
    }
    guard mkdir(destination.path, 0o700) == 0 else {
        throw Failure("Choose a new output directory with an existing parent")
    }
    let engine = AVAudioEngine()
    let player = AVAudioPlayerNode()
    engine.attach(player)
    engine.connect(player, to: engine.mainMixerNode, format: input.processingFormat)
    let mixer = engine.mainMixerNode
    // The default device can negotiate a different rate when the engine starts.
    engine.prepare()
    try engine.start()
    defer { engine.stop() }
    let busFormat = mixer.outputFormat(forBus: 0)
    guard busFormat.sampleRate > 0, busFormat.channelCount > 0 else {
        throw Failure("The system audio output is unavailable")
    }
    var fileSettings = busFormat.settings
    fileSettings[AVLinearPCMIsNonInterleaved] = false
    let output = try AVAudioFile(forWriting: destination.appendingPathComponent("player-output.caf"),
                                 settings: fileSettings)
    let finished = DispatchSemaphore(value: 0)
    let lock = NSLock()
    var frames: Int64 = 0
    var writeFailure: Error?
    mixer.installTap(onBus: 0, bufferSize: 4096, format: busFormat) { buffer, _ in
        lock.lock()
        defer { lock.unlock() }
        guard writeFailure == nil else { return }
        guard buffer.format.sampleRate == busFormat.sampleRate,
              buffer.format.channelCount == busFormat.channelCount else {
            writeFailure = Failure("The active output format changed during playback")
            return
        }
        do {
            try output.write(from: buffer)
            frames += Int64(buffer.frameLength)
        } catch { writeFailure = error }
    }
    defer {
        player.stop()
        engine.stop()
        mixer.removeTap(onBus: 0)
    }
    let start = Date()
    player.scheduleFile(input, at: nil, completionCallbackType: .dataPlayedBack) { _ in
        finished.signal()
    }
    player.play()
    guard finished.wait(timeout: .now() + seconds + 15) == .success else {
        throw Failure("The system output did not report playback completion")
    }
    // Allow the final partial tap buffer to reach the capture file.
    Thread.sleep(forTimeInterval: 0.35)
    engine.stop()
    lock.lock()
    let captured = frames, failed = writeFailure
    lock.unlock()
    if let failed { throw failed }
    guard captured > 0 else { throw Failure("The player output tap received no frames") }
    let report: [String: Any] = [
        "started_at": ISO8601DateFormatter().string(from: start),
        "finished_at": ISO8601DateFormatter().string(from: Date()),
        "source_file": source.lastPathComponent,
        "source_seconds": seconds,
        "player": "AVAudioPlayerNode on the macOS default audio output",
        "completion_callback": "dataPlayedBack",
        "capture_scope": "This process's main mixer output only",
        "captured_frames": captured,
        "output_channels": busFormat.channelCount,
        "output_sample_rate": busFormat.sampleRate,
        "human_listening_observed": false
    ]
    let data = try JSONSerialization.data(withJSONObject: report, options: [.prettyPrinted, .sortedKeys])
    try data.write(to: destination.appendingPathComponent("player.json"), options: .withoutOverwriting)
}

do {
    guard CommandLine.arguments.count == 3 else {
        throw Failure("Usage: observe_output AUDIO NEW_OUTPUT_DIRECTORY")
    }
    try observe(URL(fileURLWithPath: CommandLine.arguments[1]),
                URL(fileURLWithPath: CommandLine.arguments[2]))
} catch {
    FileHandle.standardError.write(Data((error.localizedDescription + "\n").utf8))
    exit(1)
}
