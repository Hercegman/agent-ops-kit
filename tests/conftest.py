from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from agent_ops_kit.core.models import TicketDraft
from agent_ops_kit.policy import Policy, load_policy
from agent_ops_kit.service import Service
from agent_ops_kit.state import StateStore
from agent_ops_kit.trackers.fake import FakeTracker

ROOT = Path(__file__).parent.parent
EM_DASH = chr(0x2014)
EN_DASH = chr(0x2013)


class Clock:
    """A clock the test moves by hand."""

    def __init__(self):
        self.now = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs) -> None:
        self.now += timedelta(**kwargs)


@pytest.fixture
def policy() -> Policy:
    return load_policy(ROOT / "examples" / "policy.yaml")


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def tracker(clock) -> FakeTracker:
    tracker = FakeTracker(clock=clock)
    tracker.seed(ROOT / "examples" / "seed.yaml")
    return tracker


@pytest.fixture
def service(policy, tracker, clock) -> Service:
    return Service(policy, tracker, StateStore(), actor="test-agent", clock=clock)


def make_draft(**overrides) -> TicketDraft:
    fields = {
        "project": "OPS",
        "title": "Disk alert on shop-db-1",
        "context": "The disk alert fired at 91 percent.",
        "scope": "Prune old WAL archives. No schema changes.",
        "dod": ["Disk below 70 percent", "Retention set to 7 days"],
    }
    fields.update(overrides)
    return TicketDraft(**fields)


@pytest.fixture
def draft() -> TicketDraft:
    return make_draft()
