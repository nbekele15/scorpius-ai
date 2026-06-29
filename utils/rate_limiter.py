import time
from utils.logger import get_logger

logger = get_logger(__name__)


class RateLimiter:
    """Prevents calling an API too many times too fast."""

    def __init__(self, max_calls: int, period_seconds: int):
        self.max_calls = max_calls
        self.period_seconds = period_seconds
        self.calls = []

    def check(self):
        now = time.time()
        # remove calls older than the period
        self.calls = [c for c in self.calls if now - c < self.period_seconds]

        if len(self.calls) >= self.max_calls:
            wait_time = self.period_seconds - (now - self.calls[0])
            logger.warning(f"Rate limit hit. Waiting {wait_time:.1f}s...")
            time.sleep(wait_time)

        self.calls.append(time.time())