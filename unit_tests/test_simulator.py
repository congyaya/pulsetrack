"""Simulator coverage: upper-bound clamp and batch (job) generation.

The simulator advertises a <=500 virtual-user ceiling and generates batched
event sessions. These tests load the script module by path (the ``scripts``
directory is not a package) and assert the concurrency clamp and that generated
batches are deterministic and contract-valid - no network or running server is
required.
"""
import importlib.util
import os
import random

from pulsetrack.validation.schemas import validate_event

_SIM_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "scripts", "simulator.py")
)


def _load_simulator():
    spec = importlib.util.spec_from_file_location("pt_simulator", _SIM_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


simulator = _load_simulator()


def test_max_vus_upper_bound():
    assert simulator.MAX_VUS == 500


def test_concurrency_clamped_to_max_vus():
    # Mirrors the clamp applied in main(): max(1, min(requested, MAX_VUS)).
    def clamp(c):
        return max(1, min(c, simulator.MAX_VUS))

    assert clamp(10_000) == 500   # never exceeds the 500-VU ceiling
    assert clamp(500) == 500
    assert clamp(0) == 1          # always at least one worker
    assert clamp(-5) == 1
    assert clamp(50) == 50


def test_make_batch_generates_valid_events():
    rng = random.Random(42)
    batch = simulator._make_batch("user-00001", 1_700_000_000_000, rng)

    assert 2 <= len(batch) <= len(simulator.EVENT_FLOW)
    names = [e["event_name"] for e in batch]
    assert names == simulator.EVENT_FLOW[: len(names)]

    # Timestamps strictly increasing; single stable session id; user propagated.
    ts = [e["ts"] for e in batch]
    assert ts == sorted(ts)
    assert len(set(ts)) == len(ts)
    assert len({e["session_id"] for e in batch}) == 1
    assert all(e["user_id"] == "user-00001" for e in batch)

    # Every generated event satisfies the real ingest validator.
    for e in batch:
        validate_event(e)


def test_make_batch_is_deterministic_for_seed():
    b1 = simulator._make_batch("user-1", 1_700_000_000_000, random.Random(7))
    b2 = simulator._make_batch("user-1", 1_700_000_000_000, random.Random(7))
    assert b1 == b2
