"""Unit tests for the deploy decisions.

Run: uv run --no-project --with pytest python -m pytest deploy
"""

from __future__ import annotations

import os
from pathlib import Path

import deploy


def test_ci_pending_when_no_run_yet() -> None:
    assert deploy.ci_status([]) == "pending"
    assert (
        deploy.ci_status(
            [
                {
                    "name": "Dependency Graph",
                    "status": "completed",
                    "conclusion": "success",
                }
            ]
        )
        == "pending"
    )


def test_ci_pending_while_running() -> None:
    runs = [
        {
            "name": "CI",
            "status": "in_progress",
            "conclusion": None,
            "created_at": "2026-11-28T10:00:00Z",
        }
    ]
    assert deploy.ci_status(runs) == "pending"


def test_ci_success_and_failure() -> None:
    ok = {
        "name": "CI",
        "status": "completed",
        "conclusion": "success",
        "created_at": "2026-11-28T10:00:00Z",
    }
    bad = {
        "name": "CI",
        "status": "completed",
        "conclusion": "failure",
        "created_at": "2026-11-28T09:00:00Z",
    }
    assert deploy.ci_status([ok]) == "success"
    assert deploy.ci_status([bad]) == "failure"
    # the newest run decides: a passing re-run supersedes the earlier failure
    assert deploy.ci_status([bad, ok]) == "success"


def test_prune_keeps_newest_current_and_previous() -> None:
    releases = ["r1", "r2", "r3", "r4", "r5", "r6", "r7"]
    assert deploy.to_prune(releases, current="r7", previous="r6", keep=3) == [
        "r1",
        "r2",
        "r3",
        "r4",
    ]
    # an old previous release is never pruned
    assert deploy.to_prune(releases, current="r7", previous="r1", keep=3) == [
        "r2",
        "r3",
        "r4",
    ]


def test_switch_is_atomic_and_reversible(tmp_path: Path) -> None:
    for sha in ("aaa", "bbb"):
        (tmp_path / "releases" / sha).mkdir(parents=True)
    deploy.switch(tmp_path, "aaa")
    assert deploy.current_release(tmp_path) == "aaa"
    deploy.switch(tmp_path, "bbb")
    assert deploy.current_release(tmp_path) == "bbb"
    assert os.readlink(tmp_path / "current") == "releases/bbb"
    deploy.switch(tmp_path, "aaa")  # switching back
    assert deploy.current_release(tmp_path) == "aaa"
    assert not (tmp_path / "current.new").exists()


def test_exclusive_lock_waits_for_shared_holder(tmp_path: Path) -> None:
    lock = tmp_path / "jobs.lock"
    with deploy.flock(lock, exclusive=False, wait_sec=0) as job:
        assert job
        with deploy.flock(lock, exclusive=True, wait_sec=0) as deployer:
            assert not deployer  # a running job blocks the switch
    with deploy.flock(lock, exclusive=True, wait_sec=0) as deployer:
        assert deployer


def test_rollback_holds_the_rolled_back_version(tmp_path: Path) -> None:
    for sha in ("aaa", "bbb"):
        (tmp_path / "releases" / sha).mkdir(parents=True)
    (tmp_path / "state").mkdir()
    deploy.switch(tmp_path, "bbb")
    deploy.write_state({"live": "bbb", "previous": "aaa"}, tmp_path)
    assert deploy.rollback(tmp_path) == 0
    assert deploy.current_release(tmp_path) == "aaa"
    state = deploy.read_state(tmp_path)
    # the next cycle skips a commit marked failed, so bbb is not redeployed
    assert state["failed"] == "bbb"
    assert state["live"] == "aaa"
