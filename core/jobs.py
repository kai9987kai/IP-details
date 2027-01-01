"""Keep Tk calls on the owner thread and discard cancelled or stale work."""

from collections.abc import Callable
from dataclasses import dataclass
from queue import Empty, SimpleQueue
from threading import BoundedSemaphore, Event, Thread
from time import monotonic


@dataclass
class Job:
    stop: Event
    deadline: float
    done: Callable
    failed: Callable


class Jobs:
    """Call submit, cancel and poll on the UI thread. Workers only send values."""

    def __init__(self, clock=monotonic):
        self.clock = clock
        self.active: dict[str, Job] = {}
        self.results = SimpleQueue()
        self.slots = BoundedSemaphore(5)

    def cancel(self, channel):
        job = self.active.pop(channel, None)
        if job:
            job.stop.set()

    def cancel_all(self):
        for channel in list(self.active):
            self.cancel(channel)

    def submit(self, channel, work, done, failed, timeout=15):
        self.cancel(channel)
        if not self.slots.acquire(blocking=False):
            failed("A previous request is still finishing. Please try again shortly.")
            return
        stop = Event()
        self.active[channel] = Job(stop, self.clock() + timeout, done, failed)

        def run():
            try:
                if stop.is_set():
                    return
                result = work(stop)
                self.results.put((channel, stop, True, result))
            except Exception:
                # Unexpected exception strings can contain a full provider URL.
                self.results.put((channel, stop, False, "Request failed. Check the address and connection."))
            finally:
                self.slots.release()

        Thread(target=run, daemon=True, name=f"ip-details-{channel}").start()

    def poll(self):
        for name, job in list(self.active.items()):
            if self.active.get(name) is job and self.clock() >= job.deadline:
                self.cancel(name)
                job.failed("The request timed out. Try again.")
        while True:
            try:
                name, stop, ok, value = self.results.get_nowait()
            except Empty:
                break
            if stop.is_set():
                continue
            job = self.active.pop(name)
            (job.done if ok else job.failed)(value)
