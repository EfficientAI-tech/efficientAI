"""Public API no longer serves scenario-to-metric generation."""

from __future__ import annotations


def test_generate_from_scenarios_absent_from_public_api(authenticated_client):
    payload = {
        "agent_name": "Agent",
        "production_prompt": "Help users.",
        "scenarios": [{"name": "S1", "description": "Test scenario"}],
    }
    response = authenticated_client.post(
        "/api/v1/metrics/generate-from-scenarios",
        json=payload,
    )
    # `/metrics/{metric_id}` still matches this path after the generator route is gone.
    assert response.status_code == 405
