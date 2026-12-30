"""Bounded, process-local observations of completed Ask AI requests."""

from collections import deque
from time import monotonic

WINDOW_SECONDS = 600
FAILURE_THRESHOLD = 3


class AnswerHealth:
    def __init__(self) -> None:
        self._failures: deque[float] = deque(maxlen=FAILURE_THRESHOLD)
        self._degraded_until = 0.0

    def failure(self) -> None:
        now = monotonic()
        self._failures.append(now)
        # Keep a burst visible to the monitor even if the oldest failure ages out.
        if self.degraded or (
            len(self._failures) == FAILURE_THRESHOLD and now - self._failures[0] < WINDOW_SECONDS
        ):
            self._degraded_until = now + WINDOW_SECONDS

    def success(self) -> None:
        self._failures.clear()
        self._degraded_until = 0.0

    @property
    def degraded(self) -> bool:
        return monotonic() < self._degraded_until
