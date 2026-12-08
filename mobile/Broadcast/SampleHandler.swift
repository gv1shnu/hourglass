import ReplayKit
import CryptoKit
import CoreImage
import ImageIO

final class SampleHandler: RPBroadcastSampleHandler {
    private let context = CIContext(options: [.cacheIntermediates: false])
    private var recipient: Curve25519.KeyAgreement.PublicKey?
    private var next = 0.0
    private var paused = true

    override func broadcastStarted(withSetupInfo setupInfo: [String: NSObject]?) {
        do {
            recipient = try Curve25519.KeyAgreement.PublicKey(rawRepresentation: Journal.header().recipient)
            next = 0
            paused = false
        } catch { finishBroadcastWithError(error) }
    }

    override func broadcastPaused() { paused = true }
    override func broadcastResumed() { next = 0; paused = false }
    override func broadcastFinished() { recipient = nil; paused = true }

    override func processSampleBuffer(_ sampleBuffer: CMSampleBuffer, with type: RPSampleBufferType) {
        let now = ProcessInfo.processInfo.systemUptime
        guard !paused, type == .video, now >= next, let recipient,
              let buffer = CMSampleBufferGetImageBuffer(sampleBuffer) else { return }
        guard let access = ReviewGuard(exclusive: false) else { next = now + 2; return }
        defer { withExtendedLifetime(access) {} }
        next = now + (ProcessInfo.processInfo.isLowPowerModeEnabled ? 600 : 300)
        autoreleasepool {
            do {
                var image = CIImage(cvPixelBuffer: buffer)
                if let orientation = CMGetAttachment(sampleBuffer, key: RPVideoSampleOrientationKey as CFString,
                                                      attachmentModeOut: nil) as? NSNumber {
                    image = image.oriented(forExifOrientation: orientation.int32Value)
                }
                guard let color = CGColorSpace(name: CGColorSpace.sRGB),
                      let png = context.pngRepresentation(of: image, format: .RGBA8, colorSpace: color)
                else { throw JournalError.invalid }
                try Journal.append(Observation(time: Date(), png: png), recipient: recipient)
            } catch { paused = true; finishBroadcastWithError(error) }
        }
    }
}
