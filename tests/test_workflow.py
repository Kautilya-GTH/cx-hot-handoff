import itertools

import pytest

from src import store
from src.extract import mock_llm
from src.llm import LLM
from src.store import CRMWriter, ProtectedFieldError
from src.workflow import SLA_SECONDS, handle_stage_change

MOCK = LLM("mock", mock_llm)


def run(conn, opp, stage, **kw):
    store.apply_stage_change(conn, opp, stage)
    return handle_stage_change(conn, opp, stage, MOCK, **kw)


@pytest.mark.parametrize("stage", ["Discovery", "Qualification", "Closed Lost"])
def test_non_trigger_stages_do_nothing(conn, stage):
    assert run(conn, "OPP-1001", stage) is None
    assert conn.execute("SELECT COUNT(*) FROM crm_notes").fetchone()[0] == 0


def test_late_stage_then_closed_won_adds_a_second_version(conn):
    first = run(conn, "OPP-1001", "Proposal")
    second = run(conn, "OPP-1001", "Closed Won")
    assert (first.version, second.version) == (1, 2)
    titles = [t for (t,) in conn.execute("SELECT title FROM crm_notes ORDER BY id")]
    assert "v1 (late-stage draft)" in titles[0] and "v2 (final terms)" in titles[1]
    assert len(titles) == 2                          # v1 kept, not overwritten


def test_protected_fields_never_change(conn):
    before = store.protected_snapshot(conn, "OPP-1002")
    run(conn, "OPP-1002", "Negotiation", notify=True)
    after = store.protected_snapshot(conn, "OPP-1002")
    assert before == after
    with pytest.raises(ProtectedFieldError):
        CRMWriter(conn).update_field("OPP-1002", "entitlements", "Unlimited")
    with pytest.raises(PermissionError):
        CRMWriter(conn).update_field("OPP-1002", "name", "renamed")


def test_crm_mode_syncs_to_cs_and_cs_mode_writes_directly(conn):
    r1 = run(conn, "OPP-1002", "Negotiation", mode="crm")
    assert r1.location.startswith("crm://opportunity/OPP-1002/")
    r2 = run(conn, "OPP-1003", "Proposal", mode="cs")
    assert r2.location.startswith("cs://account/ACC-003/")
    rows = conn.execute("SELECT account_id, source FROM cs_notes ORDER BY id").fetchall()
    assert rows == [("ACC-002", "crm-sync"), ("ACC-003", "hot-handoff")]
    assert conn.execute("SELECT COUNT(*) FROM crm_notes WHERE object_id = 'OPP-1003'"
                        ).fetchone()[0] == 0


def test_brief_is_marked_for_human_review(conn):
    md = run(conn, "OPP-1002", "Negotiation").markdown
    assert "Draft for review" in md and "must review it" in md


def test_notify_goes_to_outbox_without_webhook(conn, monkeypatch):
    monkeypatch.delenv("SLACK_WEBHOOK_URL", raising=False)
    result = run(conn, "OPP-1002", "Negotiation", notify=True)
    assert result.notified_via == "outbox"
    recipient, text = conn.execute("SELECT recipient, text FROM outbox").fetchone()
    assert recipient == "ae.kim" and result.location in text


def test_sla_is_measured_from_the_trigger(conn):
    ticks = itertools.count(1000, 400)       # each clock() call advances 400 s
    store.apply_stage_change(conn, "OPP-1003", "Proposal")
    result = handle_stage_change(conn, "OPP-1003", "Proposal", MOCK,
                                 clock=lambda: float(next(ticks)))
    assert result.elapsed_s > SLA_SECONDS and not result.within_sla
    assert conn.execute("SELECT within_sla FROM runs").fetchone() == (0,)


def test_event_must_match_crm_stage(conn):
    with pytest.raises(ValueError, match="CRM shows"):
        handle_stage_change(conn, "OPP-1001", "Closed Won", MOCK)   # CRM still says Discovery


def test_hallucinated_items_are_reported_in_the_brief(conn):
    def lying_llm(system, prompt):
        return ('{"commitments": [{"text": "Free onboarding forever", "source": "CALL-000@0"}],'
                ' "risks_open_items": []}')
    store.apply_stage_change(conn, "OPP-1003", "Proposal")
    result = handle_stage_change(conn, "OPP-1003", "Proposal", LLM("liar", lying_llm))
    assert result.dropped_items == 1
    assert "Free onboarding forever" not in result.markdown
    assert "1 item(s) were removed" in result.markdown
