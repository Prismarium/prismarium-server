import pytest

from prismarium.services import backoff
from prismarium.services.backoff import retry_with_backoff


class _Clock:
    """Time that only moves when the code under test sleeps."""
    def __init__(self):
        self.now, self.sleeps = 0.0, []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.fixture
def clock(monkeypatch):
    c = _Clock()
    monkeypatch.setattr(backoff.time, "monotonic", c.monotonic)
    monkeypatch.setattr(backoff.time, "sleep", c.sleep)
    monkeypatch.setattr(backoff.random, "uniform", lambda a, b: 0.0)      # no jitter unless a test asks for it
    return c


def test_it_calls_the_attempt_once_and_returns_when_it_succeeds_at_once(clock):
    calls = []
    assert retry_with_backoff(lambda: calls.append(1) or "ok", lambda r: r == "ok") == "ok"
    assert calls == [1] and clock.sleeps == []


def test_it_retries_until_the_attempt_succeeds(clock):
    results = iter(["no", "no", "yes"])
    assert retry_with_backoff(lambda: next(results), lambda r: r == "yes") == "yes"
    assert len(clock.sleeps) == 2


def test_the_delay_starts_at_the_base_and_doubles_up_to_the_maximum(clock):
    retry_with_backoff(lambda: False, lambda r: r, max_wait=30.0, base_delay=0.25, max_delay=2.0)
    assert clock.sleeps[:6] == [0.25, 0.5, 1.0, 2.0, 2.0, 2.0]


def test_it_gives_up_after_max_wait_and_returns_the_last_result(clock):
    n = []
    result = retry_with_backoff(lambda: n.append(1) or len(n), lambda r: False, max_wait=1.0, base_delay=0.25, max_delay=2.0)
    assert result == len(n)
    assert sum(clock.sleeps) <= 1.0 + 1e-9 and clock.now >= 1.0 - 1e-9


def test_the_last_sleep_never_goes_past_max_wait(clock):
    retry_with_backoff(lambda: False, lambda r: r, max_wait=0.6, base_delay=0.5, max_delay=2.0)
    assert clock.sleeps == [0.5, pytest.approx(0.1)]


def test_the_delay_varies_by_the_jitter_fraction_in_both_directions(clock, monkeypatch):
    seen = []
    monkeypatch.setattr(backoff.random, "uniform", lambda a, b: seen.append((a, b)) or 0.2)
    retry_with_backoff(lambda: False, lambda r: r, max_wait=0.3, base_delay=0.25, jitter=0.2)
    assert seen[0] == (-0.2, 0.2)
    assert clock.sleeps[0] == pytest.approx(0.25 * 1.2)


def test_it_always_calls_the_attempt_at_least_once_even_with_no_time_to_wait(clock):
    calls = []
    retry_with_backoff(lambda: calls.append(1), lambda r: False, max_wait=0.0)
    assert calls == [1]
