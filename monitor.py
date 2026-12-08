"""Generation tokens invalidate asynchronous camera and screen callbacks on every stop."""
from datetime import datetime
import time


class Monitor:
    def __init__(self, host, clock=time.monotonic, wall=time.time):
        self.host, self.clock, self.wall = host, clock, wall
        self.generation = 0
        self.running = False
        self.pending = None

    def eligible(self):
        try:
            return self.host.interactive()
        except Exception:
            return False

    def start(self):
        self.stop()
        if not self.eligible():
            raise ValueError("Unlock the local session and turn on its display.")
        self.heartbeat()
        self.running = True

    def stop(self):
        self.generation += 1
        self.running = False
        self.pending = None

    def heartbeat(self):
        self.last_beat = (self.clock(), self.wall())

    def recent(self):
        elapsed = self.clock() - self.last_beat[0]
        wall_elapsed = self.wall() - self.last_beat[1]
        return 0 <= elapsed < 18 and 0 <= wall_elapsed < 18 and abs(elapsed-wall_elapsed) < 2

    def begin(self):
        if not self.running or self.pending is not None or not self.recent() or not self.eligible():
            raise ValueError("Capture conditions changed.")
        self.generation += 1
        self.pending = (self.clock(), self.wall())
        return self.generation

    def valid(self, token):
        if not self.running or self.pending is None or self.generation != token:
            return False
        tick, wall = self.pending
        duration = self.clock() - tick
        return 0 <= duration < 8 and abs(self.wall() - wall - duration) < 2 and self.recent() and self.eligible()

    def commit(self, token, vault, label, images, camera_skip=None, screen_skipped=False):
        if not self.valid(token):
            raise ValueError("Interrupted capture discarded.")
        tick, wall = self.pending
        stamp = datetime.fromtimestamp(wall).astimezone()
        vault.record(stamp, tick, label, images, camera_skip=camera_skip, screen_skipped=screen_skipped)
        self.pending = None
