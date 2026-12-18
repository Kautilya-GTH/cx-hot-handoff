import pytest

from src.context import gather
from src.extract import SECTIONS, build_prompt, extract, mock_llm, validate
from src.llm import LLM, LLMError, parse_json


def test_prompt_contains_crm_and_tagged_transcript_lines(conn):
    prompt = build_prompt(gather(conn, "OPP-1002"))
    assert "Legal reviewing data residency" in prompt
    assert "[CALL-601@00:03:00] Leo Martins:" in prompt
    for key in SECTIONS:
        assert key in prompt


def test_mock_extracts_every_section_with_sources(conn):
    brief = extract(gather(conn, "OPP-1001"), LLM("mock", mock_llm))
    s = brief.sections
    assert [i.source for i in s["commitments"]] == ["CALL-501@00:07:45", "CALL-502@00:01:30"]
    assert any("telematics" in i.text for i in s["technical_considerations"])
    assert any("own phones" in i.text for i in s["assumptions"])
    assert {i.source for i in s["risks_open_items"]} == {"CALL-501@00:18:40", "CALL-502@00:09:10"}
    assert any("phase one" in i.text for i in s["implementation_scope"])
    small_talk = "let's catch up next week"
    assert all(small_talk not in i.text for items in s.values() for i in items)
    assert brief.dropped == 0


def test_ungrounded_items_are_dropped_and_counted():
    data = {"commitments": [{"text": "Free year of support", "source": "CALL-999@00:00:01"},
                            {"text": "Two-week onboarding", "source": "CALL-501@00:07:45"},
                            {"text": "No source at all"}]}
    brief = validate(data, frozenset({"CALL-501@00:07:45", "CRM"}))
    assert [i.text for i in brief.sections["commitments"]] == ["Two-week onboarding"]
    assert brief.dropped == 2
    assert brief.sections["risks_open_items"] == ()          # missing key -> empty


@pytest.mark.parametrize("bad", [{"commitments": "a string"}, {"risks_open_items": [42]},
                                 {"assumptions": [{"source": "CRM"}]}])
def test_malformed_replies_are_rejected(bad):
    with pytest.raises(LLMError):
        validate(bad, frozenset({"CRM"}))


def test_parse_json_handles_fences_and_rejects_garbage():
    assert parse_json('Here you go:\n```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('{"a": 2}') == {"a": 2}
    with pytest.raises(LLMError):
        parse_json("no json here")


def test_char_budget_keeps_newest_call_and_flags_truncation(conn):
    ctx = gather(conn, "OPP-1001", char_budget=200)
    assert ctx.truncated
    assert all(e.source.startswith("CALL-502") for e in ctx.excerpts)   # newest call first
    full = gather(conn, "OPP-1001")
    assert not full.truncated and len(full.excerpts) == 9
    assert full.excerpts[0].source == "CALL-501@00:02:10"                # shown oldest-first
