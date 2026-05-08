"""Step 45 / R4-7: scheduler._run_staging_cleanup invokes upload_staging.cleanup_orphans."""

from modules import scheduler


def test_run_staging_cleanup_calls_upload_staging(monkeypatch):
    called = {"n": 0}

    def fake_cleanup(max_age_seconds=3600):
        called["n"] += 1
        return 4

    from utils import upload_staging
    monkeypatch.setattr(upload_staging, "cleanup_orphans", fake_cleanup)
    scheduler._run_staging_cleanup()
    assert called["n"] == 1


def test_run_staging_cleanup_swallows_errors(monkeypatch):
    def boom(*_a, **_kw):
        raise RuntimeError("boom")

    from utils import upload_staging
    monkeypatch.setattr(upload_staging, "cleanup_orphans", boom)
    scheduler._run_staging_cleanup()  # must not raise
