import pytest
from fastapi.testclient import TestClient

from app.config import ROOT_DIR, get_settings
from app.database import init_db
from app.main import app
from evaluation.runner import EVAL_CASES, run_task3_evaluation
from transcripts.processor import chunk_transcript


class MockKnowledgeBrainClient:
    async def query(self, question: str, top_k: int = 4) -> dict:
        q = question.lower()
        if any(k in q for k in ("filter", "search", "radius", "location", "stripe", "checkout", "email")):
            return {
                "kb_reachable": True,
                "answer_status": "answered",
                "answer": "Brilliant Directories supports sidebar search widgets, Stripe gateways, and email templates.",
                "citations": [
                    {
                        "article_id": "kb1",
                        "title": "Sidebar Search & Payment Configuration",
                        "url": "https://support.brilliantdirectories.com/support/solutions/articles/100",
                        "section_heading": "Setup",
                        "score": 0.85,
                        "source_type": "documentation",
                    }
                ],
            }
        return {
            "kb_reachable": True,
            "answer_status": "insufficient_evidence",
            "answer": "No direct match found.",
            "citations": [],
        }


def test_long_context_transcript_chunking_with_overlap():
    transcript = "\n".join(
        f"[00:{i:02d}:00] Speaker{i % 2}: Requirement number {i} details for directory search and mobile responsiveness."
        for i in range(40)
    )
    chunks = chunk_transcript(transcript, max_chars=500, overlap_chars=120)
    assert len(chunks) >= 4
    assert chunks[0].speakers
    assert chunks[0].start_timestamp == "00:00:00"
    # Verify overlap preserves boundary context between consecutive chunks
    last_line_c0 = chunks[0].text.splitlines()[-1]
    assert last_line_c0 in chunks[1].text


@pytest.mark.asyncio
async def test_meeting_a_approval_gate_meeting_c_diff_and_20_evals(tmp_path, monkeypatch):
    db_file = tmp_path / "t3_scope.db"
    monkeypatch.setenv("TASK3_DB_PATH", str(db_file))
    monkeypatch.setenv("AI_MODE", "mock")
    get_settings.cache_clear()
    init_db(str(db_file))

    # Patch KnowledgeBrainClient inside orchestrator to use MockKnowledgeBrainClient
    import agents.orchestrator as orch_mod
    monkeypatch.setattr(
        "agents.agent2_product_feasibility.KnowledgeBrainClient",
        lambda *args, **kwargs: MockKnowledgeBrainClient(),
    )

    t_dir = ROOT_DIR / "sample-data" / "transcripts"
    txt_a = (t_dir / "meeting_a_website_search_mobile.txt").read_text(encoding="utf-8")
    txt_c = (t_dir / "meeting_c_followup_to_a.txt").read_text(encoding="utf-8")

    with TestClient(app) as client:
        # 1. Process Meeting A
        res_a = client.post(
            "/meetings/process",
            json={
                "project_name": "IndustrialPartsDir Upgrade",
                "client_name": "IndustrialPartsDir",
                "meeting_label": "Meeting A",
                "title": "Search, Filters & Mobile UX",
                "is_followup": False,
                "raw_transcript": txt_a,
            },
        )
        assert res_a.status_code == 200
        data_a = res_a.json()
        proj_id = data_a["project_id"]
        ver_a_id = data_a["scope_version_id"]
        assert data_a["approval_status"] == "pending_approval"
        assert len(data_a["scope"]["confirmed_requirements"]) >= 4
        phases = {t["phase"] for t in data_a["estimates"]["tasks"]}
        assert "deployment" in phases and "documentation" in phases and "testing" in phases

        # 2. Unapproved proposal cannot be sent!
        send_blocked = client.post(f"/scope-versions/{ver_a_id}/send")
        assert send_blocked.status_code == 403

        # 3. Follow-up Meeting C cannot run until baseline Meeting A is approved!
        res_c_early = client.post(
            "/meetings/process",
            json={
                "project_id": proj_id,
                "meeting_label": "Meeting C",
                "title": "Follow-up Revisions",
                "is_followup": True,
                "raw_transcript": txt_c,
            },
        )
        assert res_c_early.status_code == 400

        # 4. Approve Meeting A baseline
        app_a = client.post(
            f"/scope-versions/{ver_a_id}/approve",
            json={"reviewer_name": "Lead Consultant", "decision": "approved", "notes": "Baseline approved"},
        )
        assert app_a.status_code == 200
        send_ok = client.post(f"/scope-versions/{ver_a_id}/send")
        assert send_ok.status_code == 200

        # 5. Process Follow-up Meeting C against approved Meeting A baseline
        res_c = client.post(
            "/meetings/process",
            json={
                "project_id": proj_id,
                "meeting_label": "Meeting C",
                "title": "Follow-up Scope & Timeline Changes",
                "is_followup": True,
                "raw_transcript": txt_c,
            },
        )
        assert res_c.status_code == 200
        data_c = res_c.json()
        diff = data_c["change_report"]
        assert diff is not None
        assert len(diff["added_requirements"]) >= 2
        assert len(diff["modified_requirements"]) >= 1
        assert len(diff["removed_requirements"]) >= 1
        assert len(diff["out_of_scope_requests"]) >= 1
        assert "November 2" in diff["timeline_change"] or "4 weeks" in diff["timeline_change"]

        # Verify both versions preserved side-by-side in project detail
        proj_detail = client.get(f"/projects/{proj_id}").json()
        assert len(proj_detail["versions"]) == 2
        assert proj_detail["versions"][0]["approval_status"] == "approved"
        assert proj_detail["versions"][1]["approval_status"] == "pending_approval"

    # 6. Run 20-case Task 3 evaluation suite
    assert len(EVAL_CASES) >= 20
    eval_out = await run_task3_evaluation(
        db_path=str(db_file),
        kb_client=MockKnowledgeBrainClient(),
    )
    assert eval_out["cases_evaluated"] == 20
    assert eval_out["total_runs"] == 40
    assert all(r["passed"] for r in eval_out["results"])
