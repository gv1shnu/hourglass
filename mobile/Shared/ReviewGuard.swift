import Foundation
import Darwin

// The app holds the exclusive lock whenever its UI is visible. A broadcast
// may process a frame only while it holds the corresponding shared lock.
final class ReviewGuard {
    private let fd: Int32
    init?(exclusive: Bool) {
        guard let url = try? Journal.directory().appendingPathComponent("review.lock") else { return nil }
        let handle = Darwin.open(url.path, O_CREAT | O_RDWR, S_IRUSR | S_IWUSR)
        guard handle >= 0 else { return nil }
        guard flock(handle, (exclusive ? LOCK_EX : LOCK_SH) | LOCK_NB) == 0 else {
            Darwin.close(handle)
            return nil
        }
        fd = handle
    }
    deinit { flock(fd, LOCK_UN); Darwin.close(fd) }
}
