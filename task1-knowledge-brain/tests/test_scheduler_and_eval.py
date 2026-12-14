import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.database import init_db
from app.main import app
from evaluation.dataset import SEED_EVAL_CASES, seed_eval_dataset
from evaluation.runner import run_task1_evaluation
from ingestion.scheduler import get_scheduler_info


@pytest.mark.asyncio
async def test_scheduler_and_22_case_evaluation_suite(tmp_path, monkeypatch):
    db_file = tmp_path / "t1_eval.db"
    monkeypatch.setenv("TASK1_DB_PATH", str(db_file))
    monkeypatch.setenv("AI_MODE", "mock")
    get_settings.cache_clear()
    init_db(str(db_file))

    assert len(SEED_EVAL_CASES) >= 20
    inserted = seed_eval_dataset(str(db_file))
    assert inserted == len(SEED_EVAL_CASES)

    with TestClient(app) as client:
        sched = get_scheduler_info()
        assert sched["running"] is True
        assert sched["next_run_time"] is not None

        status_resp = client.get("/ingestion/status")
        assert status_resp.status_code == 200
        assert status_resp.json()["scheduler"]["running"] is True

        eval_summary = await run_task1_evaluation(db_path=str(db_file))
        assert eval_summary["total_runs"] == len(SEED_EVAL_CASES) * 2
        assert len(eval_summary["by_model"]) == 2

        results_resp = client.get("/evaluation/results")
        assert results_resp.status_code == 200
        data = results_resp.json()
        assert data["dataset_count"] >= 20
        assert data["executed_count"] == len(SEED_EVAL_CASES) * 2
