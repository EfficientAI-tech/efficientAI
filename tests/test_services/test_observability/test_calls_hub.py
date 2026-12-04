"""Calls hub merge pagination helpers."""

from datetime import datetime, timezone

from app.models.database import CallRecording


def test_merge_window_slices_by_global_time_order():
    from app.services.observability.calls_hub import _obs_sort_key, _trace_sort_key

    obs_old = CallRecording(created_at=datetime(2024, 1, 1, tzinfo=timezone.utc))
    obs_new = CallRecording(created_at=datetime(2024, 6, 1, tzinfo=timezone.utc))

    class Trace:
        def __init__(self, started_at):
            self.started_at = started_at

    trace_mid = Trace(datetime(2024, 3, 1, tzinfo=timezone.utc))

    merged = sorted(
        [
            (_obs_sort_key(obs_old), "obs", obs_old),
            (_obs_sort_key(obs_new), "obs", obs_new),
            (_trace_sort_key(trace_mid), "trace", trace_mid),
        ],
        key=lambda row: row[0],
        reverse=True,
    )
    kinds = [row[1] for row in merged]
    assert kinds == ["obs", "trace", "obs"]


def test_infer_session_modality_from_turns():
    from app.services.synthetic_traces.otlp_mapper import infer_session_modality_from_turns

    assert infer_session_modality_from_turns([{"extra": {"pipeline_mode": "chat"}}]) == "chat"
    assert infer_session_modality_from_turns([{"llm_ttfb_ms": 120.0}]) == "voice"
    assert infer_session_modality_from_turns([{"llm_ttfb_ms": 120.0}], transport="custom") == "chat"
    assert infer_session_modality_from_turns([{"llm_ttfb_ms": 120.0}], transport="webrtc") == "voice"
    assert infer_session_modality_from_turns([{"stt_ttfb_ms": 80.0}]) == "voice"
    assert infer_session_modality_from_turns([{"extra": {}}]) == "voice"


def test_stored_chat_upgrades_when_voice_stages_arrive():
    from app.services.synthetic_traces.otlp_mapper import compute_component_aggregates

    greeting = compute_component_aggregates(
        [{"llm_ttfb_ms": 120.0}],
        transport="custom",
    )
    assert greeting["session_modality"] == "chat"

    with_tts = compute_component_aggregates(
        [{"llm_ttfb_ms": 120.0, "tts_ttfb_ms": 80.0}],
        transport="custom",
        existing_aggregates=greeting,
    )
    assert with_tts["session_modality"] == "voice"

    kept = compute_component_aggregates(
        [{"llm_ttfb_ms": 90.0}],
        transport="custom",
        existing_aggregates={"session_modality": "voice"},
    )
    assert kept["session_modality"] == "voice"