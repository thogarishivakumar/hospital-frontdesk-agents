from frontdesk import triage


def test_keyword_maps_to_department():
    result = triage.suggest("I have a pain in my knee when I walk")
    assert result["department"] == "Orthopaedics"
    assert result["matched_on"] == "knee"
    assert result["urgent"] is False


def test_emergency_marker_is_flagged():
    result = triage.suggest("crushing chest pain at rest")
    assert result["department"] == "Cardiology"
    assert result["urgent"] is True
    assert "108" in result["advice"]


def test_unknown_symptoms_do_not_invent_a_department():
    result = triage.suggest("I feel generally unwell")
    assert result["department"] is None
    assert "note" in result
