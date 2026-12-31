from collections import OrderedDict, deque
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta


@dataclass
class RateLimitResult:
    allowed: bool
    reason: str | None = None
    retry_after: int = 0


def seconds_until_reset(now: float) -> int:
    dt = datetime.fromtimestamp(now, tz=UTC)
    nxt = (dt + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return int((nxt - dt).total_seconds())


# The per-client window is local to one worker. The durable daily budget
# and concurrency checks are shared in PostgreSQL.
@dataclass
class RateLimiter:
    per_ip_limit: int
    window_seconds: int
    global_daily_cap: int
    _hits: OrderedDict[str, deque[float]] = field(default_factory=OrderedDict)
    _global_day: str = ""
    _global_count: int = 0

    def check(self, ip: str, now: float) -> RateLimitResult:
        day = datetime.fromtimestamp(now, tz=UTC).strftime("%Y-%m-%d")
        if day != self._global_day:
            self._global_day = day
            self._global_count = 0

        cutoff = now - self.window_seconds
        # Buckets are ordered by the last accepted hit. Remove inactive clients
        # on the next verified attempt, even if those clients never return.
        while self._hits and next(iter(self._hits.values()))[-1] <= cutoff:
            self._hits.popitem(last=False)

        dq = self._hits.get(ip)
        if dq is not None:
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if not dq:
                # Wall-clock corrections can reorder the most recent timestamps.
                del self._hits[ip]
                dq = None
            elif len(dq) >= self.per_ip_limit:
                retry = int(dq[0] + self.window_seconds - now) + 1
                return RateLimitResult(False, "per_ip", max(retry, 1))

        if self._global_count >= self.global_daily_cap:
            return RateLimitResult(False, "global", seconds_until_reset(now))

        if dq is None:
            dq = self._hits[ip] = deque()
        else:
            self._hits.move_to_end(ip)
        dq.append(now)
        self._global_count += 1
        return RateLimitResult(True)
