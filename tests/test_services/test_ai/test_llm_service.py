"""Service-layer tests for LLM service."""

import importlib
from types import SimpleNamespace
from uuid import uuid4

import pytest
from loguru import logger

from app.models.enums import ModelProvider
from app.services.ai.llm_service import LLMService

llm_module = importlib.import_module("app.services.ai.llm_service")


def _mock_org_db(org_settings=None):
    org = SimpleNamespace(llm_gateway_settings=org_settings)
    return SimpleNamespace(
        query=lambda *_args, **_kwargs: SimpleNamespace(
            filter=lambda *_a, **_k: SimpleNamespace(first=lambda: org)
        )
    )


@pytest.fixture(autouse=True)
def _reset_llm_gateway_settings():
    from app.config import settings

    original = (
        settings.LLM_GATEWAY_ENABLED,
        settings.LLM_GATEWAY_BASE_URL,
        settings.LLM_GATEWAY_VIRTUAL_KEY,
        settings.LLM_GATEWAY_PASSTHROUGH_PROVIDER_KEYS,
    )
    settings.LLM_GATEWAY_ENABLED = False
    settings.LLM_GATEWAY_BASE_URL = None
    settings.LLM_GATEWAY_VIRTUAL_KEY = None
    settings.LLM_GATEWAY_PASSTHROUGH_PROVIDER_KEYS = True
    yield
    (
        settings.LLM_GATEWAY_ENABLED,
        settings.LLM_GATEWAY_BASE_URL,
        settings.LLM_GATEWAY_VIRTUAL_KEY,
        settings.LLM_GATEWAY_PASSTHROUGH_PROVIDER_KEYS,
    ) = original


def test_litellm_model_name_maps_known_provider_prefixes():
    assert LLMService._litellm_model_name(ModelProvider.OPENAI, "gpt-4o") == "openai/gpt-4o"
    assert LLMService._litellm_model_name(ModelProvider.GOOGLE, "gemini-1.5-pro") == "gemini/gemini-1.5-pro"
    assert LLMService._litellm_model_name(ModelProvider.AWS, "claude") == "bedrock/claude"
    assert LLMService._litellm_model_name(ModelProvider.XAI, "grok-4.3") == "xai/grok-4.3"
    assert (
        LLMService._litellm_model_name(ModelProvider.FIREWORKS, "deepseek-v4-pro")
        == "fireworks_ai/accounts/fireworks/models/deepseek-v4-pro"
    )
    assert (
        LLMService._litellm_model_name(ModelProvider.FIREWORKS, "kimi-k2p6")
        == "fireworks_ai/accounts/fireworks/models/kimi-k3"
    )
    assert (
        LLMService._litellm_model_name(
            ModelProvider.FIREWORKS,
            "accounts/fireworks/models/kimi-k2p6-fast",
        )
        == "fireworks_ai/accounts/fireworks/models/kimi-k3-fast"
    )
    assert (
        LLMService._litellm_model_name(
            ModelProvider.TOGETHER, "together/Tev1-4B-experimental"
        )
        == "together_ai/together/Tev1-4B-experimental"
    )
    assert (
        LLMService._litellm_model_name(
            ModelProvider.TOGETHER, "meta-llama/Meta-Llama-3.1-8B-Instruct-Turbo"
        )
        == "together_ai/meta-llama/Meta-Llama-3.1-8B-Instruct-Turbo"
    )
    assert (
        LLMService._litellm_model_name(ModelProvider.TYPESAFE, "jev-1.13.0")
        == "typesafe/jev-1.13.0"
    )
    assert (
        LLMService._litellm_model_name(ModelProvider.SARVAM, "sarvam-30b")
        == "sarvam/sarvam-30b"
    )
    assert (
        LLMService._litellm_model_name(ModelProvider.AZURE, "azure-gpt-5-mini")
        == "azure/gpt-5-mini"
    )
    assert (
        LLMService._litellm_model_name(ModelProvider.AZURE, "azure-openai-gpt4")
        == "azure/gpt-4"
    )
    assert (
        LLMService._litellm_model_name(
            ModelProvider.OPENROUTER, "anthropic/claude-sonnet-4"
        )
        == "openrouter/anthropic/claude-sonnet-4"
    )
    assert (
        LLMService._litellm_model_name(
            ModelProvider.OPENROUTER, "openrouter/openai/gpt-4o"
        )
        == "openrouter/openai/gpt-4o"
    )
    assert (
        LLMService._litellm_model_name(ModelProvider.GOOGLE, "gemini-decision-1")
        == "gemini/gemini-decision-1"
    )
    assert (
        LLMService._litellm_model_name(
            ModelProvider.AZURE, "Microsoft-Decision-1.1"
        )
        == "azure_ai/Microsoft-Decision-1.1"
    )


def test_generate_response_azure_ai_skips_openai_deployment_rewrite(monkeypatch):
    """azure_ai/ models must not get Azure OpenAI endpoint kwargs or openai/ rewrite."""
    service = LLMService()
    provider = SimpleNamespace(
        provider=ModelProvider.AZURE.value,
        api_key="enc",
        endpoint_url="https://my-inferece.services.ai.azure.com",
    )
    monkeypatch.setattr(service, "_get_ai_provider", lambda *_a, **_k: provider)
    monkeypatch.setattr(
        llm_module,
        "resolve_integration_for_call",
        lambda *_a, **_k: None,
    )
    monkeypatch.setattr(service, "_resolve_api_key", lambda *_a, **_k: "azure-key")
    monkeypatch.setattr(
        llm_module,
        "resolve_litellm_api_key",
        lambda *_a, **_k: "azure-key",
    )
    monkeypatch.setattr(
        llm_module,
        "resolve_effective_routing",
        lambda *_a, **_k: (None, "direct"),
    )
    monkeypatch.setattr(
        llm_module,
        "resolve_litellm_model",
        lambda workload_model_str, gateway_active, credential: workload_model_str,
    )
    monkeypatch.setattr(llm_module, "apply_llm_gateway", lambda kwargs, **_: kwargs)
    monkeypatch.setattr(
        "app.database.release_read_only_session",
        lambda _db: None,
    )

    captured: dict = {}

    def fake_completion(**kwargs):
        captured.update(kwargs)

        class _Msg:
            content = "ok"

        class _Choice:
            message = _Msg()
            finish_reason = "stop"

        class _Usage:
            prompt_tokens = 1
            completion_tokens = 1
            total_tokens = 2

        return SimpleNamespace(choices=[_Choice()], usage=_Usage())

    monkeypatch.setattr(llm_module.litellm, "completion", fake_completion)

    service.generate_response(
        messages=[{"role": "user", "content": "Hello!"}],
        llm_provider=ModelProvider.AZURE,
        llm_model="Microsoft-Decision-1.1",
        organization_id=uuid4(),
        db=_mock_org_db(),
    )

    assert captured["model"] == "azure_ai/Microsoft-Decision-1.1"
    assert captured.get("api_base") == "https://my-inferece.services.ai.azure.com"
    assert "azure_endpoint" not in captured
    assert "api_version" not in captured


def test_azure_ai_inference_uses_endpoint_from_call_config(monkeypatch):
    service = LLMService()
    monkeypatch.setattr(service, "_get_ai_provider", lambda *_a, **_k: None)
    monkeypatch.setattr(
        llm_module,
        "resolve_integration_for_call",
        lambda *_a, **_k: None,
    )
    monkeypatch.setattr(service, "_resolve_api_key", lambda *_a, **_k: "azure-key")
    monkeypatch.setattr(
        llm_module,
        "resolve_litellm_api_key",
        lambda *_a, **_k: "azure-key",
    )
    monkeypatch.setattr(
        llm_module,
        "resolve_effective_routing",
        lambda *_a, **_k: (None, "direct"),
    )
    monkeypatch.setattr(
        llm_module,
        "resolve_litellm_model",
        lambda workload_model_str, gateway_active, credential: workload_model_str,
    )
    monkeypatch.setattr(llm_module, "apply_llm_gateway", lambda kwargs, **_: kwargs)
    monkeypatch.setattr(
        "app.database.release_read_only_session",
        lambda _db: None,
    )

    captured: dict = {}

    def fake_completion(**kwargs):
        captured.update(kwargs)

        class _Msg:
            content = "ok"

        class _Choice:
            message = _Msg()
            finish_reason = "stop"

        class _Usage:
            prompt_tokens = 1
            completion_tokens = 1
            total_tokens = 2

        return SimpleNamespace(choices=[_Choice()], usage=_Usage())

    monkeypatch.setattr(llm_module.litellm, "completion", fake_completion)

    service.generate_response(
        messages=[{"role": "user", "content": "Hello!"}],
        llm_provider=ModelProvider.AZURE,
        llm_model="Microsoft-Decision-1.1",
        organization_id=uuid4(),
        db=_mock_org_db(),
        llm_config={
            "azure_endpoint": "https://override.services.ai.azure.com",
        },
    )

    assert captured.get("api_base") == "https://override.services.ai.azure.com"


def test_generate_response_raises_when_provider_not_configured(monkeypatch):
    service = LLMService()
    monkeypatch.setattr(service, "_get_ai_provider", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(llm_module, "resolve_integration_for_call", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(service, "_resolve_api_key", lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("AI provider sarvam not configured for this organization.")))

    with pytest.raises(RuntimeError, match="not configured"):
        service.generate_response(
            messages=[{"role": "user", "content": "hello"}],
            llm_provider=ModelProvider.OPENAI,
            llm_model="gpt-4o-mini",
            organization_id=uuid4(),
            db=object(),
        )


def test_generate_response_releases_read_session_before_http(monkeypatch):
    service = LLMService()
    monkeypatch.setattr(service, "_get_ai_provider", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(llm_module, "resolve_integration_for_call", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(service, "_resolve_api_key", lambda *_args, **_kwargs: "decrypted-key")

    events = []

    def _rollback():
        events.append("rollback")

    def _completion(**_kwargs):
        events.append("http")
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="ok"),
                    finish_reason="stop",
                )
            ],
            usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1, total_tokens=2),
        )

    monkeypatch.setattr(llm_module.litellm, "completion", _completion)
    db = SimpleNamespace(
        new=[],
        dirty=[],
        deleted=[],
        rollback=_rollback,
        query=_mock_org_db().query,
    )
    result = service.generate_response(
        messages=[{"role": "user", "content": "hello"}],
        llm_provider=ModelProvider.OPENAI,
        llm_model="gpt-4o-mini",
        organization_id=uuid4(),
        db=db,
    )
    assert result["text"] == "ok"
    assert events == ["rollback", "http"]


def test_generate_response_keeps_session_with_pending_writes(monkeypatch):
    service = LLMService()
    monkeypatch.setattr(service, "_get_ai_provider", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(llm_module, "resolve_integration_for_call", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(service, "_resolve_api_key", lambda *_args, **_kwargs: "decrypted-key")
    rolled_back = []
    monkeypatch.setattr(
        llm_module.litellm,
        "completion",
        lambda **_kwargs: SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="ok"),
                    finish_reason="stop",
                )
            ],
            usage=None,
        ),
    )
    db = SimpleNamespace(
        new=["pending-row"],
        dirty=[],
        deleted=[],
        rollback=lambda: rolled_back.append(True),
        query=_mock_org_db().query,
    )
    service.generate_response(
        messages=[{"role": "user", "content": "hello"}],
        llm_provider=ModelProvider.OPENAI,
        llm_model="gpt-4o-mini",
        organization_id=uuid4(),
        db=db,
    )
    assert rolled_back == []


def test_generate_response_success_with_normalized_usage(monkeypatch):
    service = LLMService()
    monkeypatch.setattr(service, "_get_ai_provider", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(llm_module, "resolve_integration_for_call", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        service,
        "_resolve_api_key",
        lambda *_args, **_kwargs: "decrypted-key",
    )

    # ``llm_service.generate_response`` reads ``finish_reason`` off the
    # first choice to flag truncated outputs (so JSON-parsing callers
    # can blame the right thing). The stub has to include it; "stop"
    # = the normal completion path.
    fake_response = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content="hello from model"),
                finish_reason="stop",
            )
        ],
        usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15),
    )
    monkeypatch.setattr(llm_module.litellm, "completion", lambda **_kwargs: fake_response)

    result = service.generate_response(
        messages=[{"role": "user", "content": "hello"}],
        llm_provider=ModelProvider.OPENAI,
        llm_model="gpt-4o-mini",
        organization_id=uuid4(),
        db=_mock_org_db(),
        temperature=0.2,
    )

    assert result["text"] == "hello from model"
    assert result["model"] == "gpt-4o-mini"
    assert result["usage"]["total_tokens"] == 15
    assert result["processing_time"] >= 0


def test_generate_response_applies_llm_gateway(monkeypatch):
    from app.config import settings

    settings.LLM_GATEWAY_ENABLED = True
    settings.LLM_GATEWAY_BASE_URL = "http://localhost:8080/litellm"
    settings.LLM_GATEWAY_VIRTUAL_KEY = "test-vk"

    service = LLMService()
    monkeypatch.setattr(
        service,
        "_get_ai_provider",
        lambda *_args, **_kwargs: SimpleNamespace(api_key="encrypted-key"),
    )

    encryption_module = importlib.import_module("app.core.encryption")
    monkeypatch.setattr(encryption_module, "decrypt_api_key", lambda value: f"decrypted::{value}")

    captured = {}

    def _fake_completion(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="via bifrost"),
                    finish_reason="stop",
                )
            ],
            usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1, total_tokens=2),
        )

    monkeypatch.setattr(llm_module.litellm, "completion", _fake_completion)

    org_id = uuid4()
    db = _mock_org_db()

    result = service.generate_response(
        messages=[{"role": "user", "content": "hello"}],
        llm_provider=ModelProvider.OPENAI,
        llm_model="gpt-4o-mini",
        organization_id=org_id,
        db=db,
    )

    assert result["text"] == "via bifrost"
    assert captured.get("api_base") != "http://localhost:8080/litellm"
    assert "x-bf-vk" not in (captured.get("extra_headers") or {})


def test_generate_response_together_tev_skips_gateway_and_uses_provider_key(monkeypatch):
    """Together Tev must call Together directly with the org API key when routing is direct."""
    from app.config import settings

    settings.LLM_GATEWAY_ENABLED = True
    settings.LLM_GATEWAY_BASE_URL = "http://localhost:8080/litellm"
    settings.LLM_GATEWAY_VIRTUAL_KEY = "test-vk"
    settings.LLM_GATEWAY_PASSTHROUGH_PROVIDER_KEYS = False

    service = LLMService()
    monkeypatch.setattr(
        service,
        "_get_ai_provider",
        lambda *_args, **_kwargs: SimpleNamespace(
            api_key="encrypted-together",
            provider="together",
            routing_mode="direct",
        ),
    )
    encryption_module = importlib.import_module("app.core.encryption")
    monkeypatch.setattr(
        encryption_module,
        "decrypt_api_key",
        lambda value: "together-real-key" if value == "encrypted-together" else value,
    )

    captured = {}
    completion_called = {"value": False}

    def _fake_completion(**kwargs):
        completion_called["value"] = True
        captured.update(kwargs)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(message=SimpleNamespace(content="A"), finish_reason="stop")
            ],
            usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1, total_tokens=2),
        )

    monkeypatch.setattr(llm_module.litellm, "completion", _fake_completion)

    service.generate_response(
        messages=[
            {"role": "system", "content": "pick one"},
            {"role": "user", "content": '{"state":"hi","question":"q?","options":[]}'},
        ],
        llm_provider=ModelProvider.TOGETHER,
        llm_model="together/Tev1-4B-experimental",
        organization_id=uuid4(),
        db=_mock_org_db({"enabled": True}),
    )

    assert completion_called["value"] is True
    assert captured["api_key"] == "together-real-key"
    assert captured["model"] == "together_ai/together/Tev1-4B-experimental"
    assert "api_base" not in captured


def test_generate_response_together_tev_uses_direct_routing_on_public_stub(monkeypatch):
    """Public stub always routes Tev directly, even when the credential asks for the gateway."""
    from app.config import settings

    settings.LLM_GATEWAY_ENABLED = True
    settings.LLM_GATEWAY_BASE_URL = "http://localhost:8080/litellm"
    settings.LLM_GATEWAY_VIRTUAL_KEY = "test-vk"
    settings.LLM_GATEWAY_PASSTHROUGH_PROVIDER_KEYS = False

    license_module = importlib.import_module("app.core.license")
    monkeypatch.setattr(license_module, "has_valid_license", lambda *_a, **_k: True)

    service = LLMService()
    monkeypatch.setattr(
        service,
        "_get_ai_provider",
        lambda *_args, **_kwargs: SimpleNamespace(
            api_key="encrypted-together",
            provider="together",
            routing_mode="gateway",
        ),
    )
    encryption_module = importlib.import_module("app.core.encryption")
    monkeypatch.setattr(
        encryption_module,
        "decrypt_api_key",
        lambda value: "together-real-key" if value == "encrypted-together" else value,
    )

    completion_called = {"value": False}

    def _fake_completion(**_kwargs):
        completion_called["value"] = True
        return SimpleNamespace(
            choices=[
                SimpleNamespace(message=SimpleNamespace(content="A"), finish_reason="stop")
            ],
            usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1, total_tokens=2),
        )

    monkeypatch.setattr(llm_module.litellm, "completion", _fake_completion)

    service.generate_response(
        messages=[{"role": "user", "content": "hello"}],
        llm_provider=ModelProvider.TOGETHER,
        llm_model="together/Tev1-4B-experimental",
        organization_id=uuid4(),
        db=_mock_org_db({"enabled": True}),
    )

    assert completion_called["value"] is True


def test_generate_response_together_tev_ignores_gateway_model_alias(monkeypatch):
    """Direct Tev calls must use the workload model, not a gateway-only alias."""
    from app.config import settings

    settings.LLM_GATEWAY_ENABLED = True
    settings.LLM_GATEWAY_BASE_URL = "http://localhost:8080/litellm"
    settings.LLM_GATEWAY_VIRTUAL_KEY = "test-vk"

    service = LLMService()
    monkeypatch.setattr(
        service,
        "_get_ai_provider",
        lambda *_args, **_kwargs: SimpleNamespace(
            api_key="encrypted-together",
            provider="together",
            routing_mode="direct",
            gateway_model="org-gateway-only/tev-alias",
        ),
    )
    encryption_module = importlib.import_module("app.core.encryption")
    monkeypatch.setattr(
        encryption_module,
        "decrypt_api_key",
        lambda value: "together-real-key" if value == "encrypted-together" else value,
    )

    captured = {}

    def _fake_completion(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(message=SimpleNamespace(content="A"), finish_reason="stop")
            ],
            usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1, total_tokens=2),
        )

    monkeypatch.setattr(llm_module.litellm, "completion", _fake_completion)

    service.generate_response(
        messages=[{"role": "user", "content": "hello"}],
        llm_provider=ModelProvider.TOGETHER,
        llm_model="together/Tev1-4B-experimental",
        organization_id=uuid4(),
        db=_mock_org_db({"enabled": True}),
    )

    assert captured["model"] == "together_ai/together/Tev1-4B-experimental"
    assert "gateway-only" not in captured["model"]


def test_generate_response_sarvam_integration_direct_skips_gateway(monkeypatch):
    """Integration LLM credentials must honour per-credential direct routing."""
    from app.config import settings

    settings.LLM_GATEWAY_ENABLED = True
    settings.LLM_GATEWAY_BASE_URL = "http://localhost:8080/litellm"
    settings.LLM_GATEWAY_VIRTUAL_KEY = "test-vk"

    service = LLMService()
    integration = SimpleNamespace(routing_mode="direct")
    monkeypatch.setattr(service, "_get_ai_provider", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        llm_module,
        "resolve_integration_for_call",
        lambda *_args, **_kwargs: integration,
    )
    monkeypatch.setattr(
        service,
        "_resolve_api_key",
        lambda *_args, **_kwargs: "sarvam-api-key",
    )

    captured = {}

    def _fake_completion(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="sarvam reply"),
                    finish_reason="stop",
                )
            ],
            usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1, total_tokens=2),
        )

    monkeypatch.setattr(llm_module.litellm, "completion", _fake_completion)

    result = service.generate_response(
        messages=[{"role": "user", "content": "hello"}],
        llm_provider=ModelProvider.SARVAM,
        llm_model="sarvam-30b",
        organization_id=uuid4(),
        db=_mock_org_db(),
    )

    assert result["text"] == "sarvam reply"
    assert captured["model"] == "sarvam/sarvam-30b"
    assert captured.get("api_base") is None
    assert captured.get("custom_llm_provider") is None
    assert captured["api_key"] == "sarvam-api-key"


def test_generate_response_wraps_litellm_errors(monkeypatch):
    service = LLMService()
    monkeypatch.setattr(service, "_get_ai_provider", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(llm_module, "resolve_integration_for_call", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        service,
        "_resolve_api_key",
        lambda *_args, **_kwargs: "decrypted-key",
    )

    monkeypatch.setattr(
        llm_module.litellm,
        "completion",
        lambda **_kwargs: (_ for _ in ()).throw(RuntimeError("provider timeout")),
    )

    with pytest.raises(RuntimeError, match="LLM generation failed"):
        service.generate_response(
            messages=[{"role": "user", "content": "hello"}],
            llm_provider=ModelProvider.OPENAI,
            llm_model="gpt-4o-mini",
            organization_id=uuid4(),
            db=_mock_org_db(),
        )


def test_generate_response_redacts_gemini_header_in_error_message(monkeypatch):
    service = LLMService()
    monkeypatch.setattr(service, "_get_ai_provider", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(llm_module, "resolve_integration_for_call", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        service,
        "_resolve_api_key",
        lambda *_args, **_kwargs: "decrypted-key",
    )
    leaky = (
        "Error: 400 - Bad Request - "
        "{'Content-Type': 'application/json', "
        "'x-goog-api-key': 'AIzaSyBadBadBadBadBadBadBadBadBadBa'}"
    )
    monkeypatch.setattr(
        llm_module.litellm,
        "completion",
        lambda **_kwargs: (_ for _ in ()).throw(RuntimeError(leaky)),
    )

    with pytest.raises(RuntimeError, match="LLM generation failed") as exc_info:
        service.generate_response(
            messages=[{"role": "user", "content": "hello"}],
            llm_provider=ModelProvider.OPENAI,
            llm_model="gpt-4o-mini",
            organization_id=uuid4(),
            db=_mock_org_db(),
        )

    msg = str(exc_info.value)
    assert "AIzaSy" not in msg
    assert "x-goog-api-key" not in msg


def test_generate_response_redacts_multi_provider_secrets_in_error_and_logs(monkeypatch):
    """Neither the raised error nor the boundary log may carry raw credentials.

    The log sink here does NOT redact, so this exercises log_exception_safely
    on its own rather than relying on the configure_logging() sink.
    """
    service = LLMService()
    monkeypatch.setattr(service, "_get_ai_provider", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(llm_module, "resolve_integration_for_call", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(service, "_resolve_api_key", lambda *_args, **_kwargs: "decrypted-key")
    google_key = "AIzaSyBadBadBadBadBadBadBadBadBadBa"
    leaky = (
        "litellm.APIError: request headers={'Authorization': 'Bearer sk-proj-abc123def456', "
        f"'xi-api-key': 'el_secret_999', 'x-goog-api-key': '{google_key}'}} "
        "kwargs api_key='sk-ant-api03-SECRETSECRET' token=dg_SECRET_TOKEN"
    )
    secrets = [
        google_key,
        "x-goog-api-key",
        "sk-proj-abc123def456",
        "el_secret_999",
        "sk-ant-api03-SECRETSECRET",
        "dg_SECRET_TOKEN",
    ]
    monkeypatch.setattr(
        llm_module.litellm,
        "completion",
        lambda **_kwargs: (_ for _ in ()).throw(RuntimeError(leaky)),
    )

    records = []
    handler_id = logger.add(records.append, format="{message}", diagnose=False, backtrace=False)
    try:
        with pytest.raises(RuntimeError, match="LLM generation failed") as exc_info:
            service.generate_response(
                messages=[{"role": "user", "content": "hello"}],
                llm_provider=ModelProvider.OPENAI,
                llm_model="gpt-4o-mini",
                organization_id=uuid4(),
                db=_mock_org_db(),
            )
    finally:
        logger.remove(handler_id)

    msg = str(exc_info.value)
    logged = "".join(records)
    assert "LiteLLM call failed" in logged
    for secret in secrets:
        assert secret not in msg
        assert secret not in logged
    # Original exception stays attached for debugging.
    assert exc_info.value.__cause__ is not None


def test_build_azure_litellm_kwargs_from_provider_endpoint_url():
    provider = SimpleNamespace(
        name="Should Not Be Used",
        endpoint_url="https://my-resource.openai.azure.com/",
    )
    kwargs, remaining, uses_v1 = llm_module._build_azure_litellm_kwargs(provider, None)

    assert uses_v1 is True
    assert kwargs["api_base"] == "https://my-resource.openai.azure.com/openai/v1"
    assert "azure_endpoint" not in kwargs
    assert remaining is None


def test_build_azure_litellm_kwargs_from_provider_name():
    provider = SimpleNamespace(name="https://my-resource.openai.azure.com/")
    kwargs, remaining, uses_v1 = llm_module._build_azure_litellm_kwargs(provider, None)

    assert uses_v1 is True
    assert kwargs["api_base"] == "https://my-resource.openai.azure.com/openai/v1"
    assert "azure_endpoint" not in kwargs
    assert remaining is None


def test_build_azure_litellm_kwargs_normalizes_v1_chat_completions_url():
    provider = SimpleNamespace(
        name="https://eaitest-resource.openai.azure.com/openai/v1/chat/completions"
    )
    kwargs, remaining, uses_v1 = llm_module._build_azure_litellm_kwargs(provider, None)

    assert uses_v1 is True
    assert kwargs["api_base"] == "https://eaitest-resource.openai.azure.com/openai/v1"
    assert "azure_endpoint" not in kwargs
    assert remaining is None


def test_build_azure_litellm_kwargs_from_config():
    kwargs, remaining, uses_v1 = llm_module._build_azure_litellm_kwargs(
        None,
        {
            "azure_endpoint": "https://foundry.example.com",
            "api_version": "2024-10-21",
            "temperature": 0.2,
        },
    )

    assert uses_v1 is False
    assert kwargs["api_base"] == "https://foundry.example.com"
    assert kwargs["azure_endpoint"] == "https://foundry.example.com"
    assert kwargs["api_version"] == "2024-10-21"
    assert remaining == {"temperature": 0.2}


def test_generate_response_azure_foundry_uses_openai_v1_routing(monkeypatch):
    service = LLMService()
    provider = SimpleNamespace(
        api_key="encrypted-key",
        endpoint_url="https://eaitest-resource.openai.azure.com",
        name="Azure Test",
    )
    monkeypatch.setattr(service, "_get_ai_provider", lambda *_args, **_kwargs: provider)

    encryption_module = importlib.import_module("app.core.encryption")
    monkeypatch.setattr(encryption_module, "decrypt_api_key", lambda value: "azure-api-key")

    captured = {}

    def _fake_completion(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="azure ok"),
                    finish_reason="stop",
                )
            ],
            usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1, total_tokens=2),
        )

    monkeypatch.setattr(llm_module.litellm, "completion", _fake_completion)

    result = service.generate_response(
        messages=[{"role": "user", "content": "hello"}],
        llm_provider=ModelProvider.AZURE,
        llm_model="azure-gpt-5-mini",
        organization_id=uuid4(),
        db=_mock_org_db(),
    )

    assert result["text"] == "azure ok"
    assert captured["model"] == "openai/gpt-5-mini"
    assert captured["api_base"] == "https://eaitest-resource.openai.azure.com/openai/v1"
    assert "azure_endpoint" not in captured


def test_normalize_openai_compatible_api_base_strips_chat_completions():
    assert (
        llm_module._normalize_openai_compatible_api_base(
            "https://api.ai.kodekloud.com/v1/chat/completions"
        )
        == "https://api.ai.kodekloud.com/v1"
    )


def test_apply_direct_custom_provider_kwargs_sets_api_base_and_model():
    provider = SimpleNamespace(
        endpoint_url="https://api.ai.kodekloud.com/v1",
        gateway_base_url=None,
    )
    out = llm_module._apply_direct_custom_provider_kwargs(
        {"model": "custom/typesafe/jev-1.13.0", "api_key": "sekret"},
        ai_provider=provider,
    )
    assert out["api_base"] == "https://api.ai.kodekloud.com/v1"
    assert out["model"] == "openai/typesafe/jev-1.13.0"
    assert out["custom_llm_provider"] == "openai"
