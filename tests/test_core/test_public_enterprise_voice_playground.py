"""Public build leaves voice playground and blind tests to the private edition."""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_moved_voice_playground_modules_are_absent_from_public_tree():
    missing = [
        REPO_ROOT / "app" / "api" / "v1" / "routes" / "voice_playground.py",
        REPO_ROOT / "app" / "api" / "v1" / "routes" / "public_blind_test.py",
        REPO_ROOT / "app" / "workers" / "tasks" / "tts_comparison.py",
        REPO_ROOT / "app" / "workers" / "tasks" / "tts_report.py",
        REPO_ROOT / "app" / "services" / "reporting" / "voice_playground_report_service.py",
        REPO_ROOT / "app" / "templates" / "reports" / "voice_playground_report.html",
        REPO_ROOT / "frontend" / "src" / "pages" / "playground" / "voice",
        REPO_ROOT / "frontend" / "src" / "pages" / "public" / "BlindTestForm.tsx",
    ]
    for path in missing:
        assert not path.exists(), f"{path} should live in the private edition"


def test_public_api_does_not_register_voice_playground_routers():
    api_source = (REPO_ROOT / "app" / "api" / "v1" / "api.py").read_text(encoding="utf-8")
    assert "voice_playground" not in api_source
    assert "public_blind_test" not in api_source
    assert "include_router(voice_playground" not in api_source
    assert "include_router(public_blind_test" not in api_source


def test_public_workers_do_not_register_tts_tasks():
    tasks_init = (REPO_ROOT / "app" / "workers" / "tasks" / "__init__.py").read_text(
        encoding="utf-8"
    )
    celery_source = (REPO_ROOT / "app" / "workers" / "celery_app.py").read_text(
        encoding="utf-8"
    )
    assert "tts_comparison" not in tasks_init
    assert "tts_report" not in tasks_init
    assert "generate_tts_comparison_task" not in celery_source
    assert "evaluate_tts_comparison_task" not in celery_source
    assert "generate_tts_report_pdf_task" not in celery_source


def test_public_keeps_tts_migrations_and_shared_tts_service():
    assert (REPO_ROOT / "app" / "migrations" / "003_add_tts_comparison_tables.py").exists()
    assert (REPO_ROOT / "app" / "migrations" / "023_add_blind_test_share_tables.py").exists()
    assert (REPO_ROOT / "app" / "services" / "ai" / "tts_service.py").exists()
    assert (REPO_ROOT / "frontend" / "src" / "pages" / "playground" / "agent").exists()


def test_public_frontend_uses_voice_playground_fallbacks():
    app_source = (REPO_ROOT / "frontend" / "src" / "App.tsx").read_text(encoding="utf-8")
    fallback_root = REPO_ROOT / "frontend" / "src" / "_fallbacks" / "enterprise"

    assert "@enterprise/voice_playground" in app_source
    assert "./pages/playground/voice/VoicePlayground" not in app_source
    assert "./pages/public/BlindTestForm" not in app_source
    assert (fallback_root / "voice_playground" / "index.ts").exists()
    assert (fallback_root / "voice_playground" / "VoicePlayground.tsx").exists()
    assert (fallback_root / "voice_playground" / "BlindTestForm.tsx").exists()
    assert 'feature="voice_playground"' in app_source
    playground_route = app_source.split('path="voice-playground"', 1)[1][:280]
    assert 'EnterpriseGate feature="voice_playground"' in playground_route
    assert "VITE_IS_ENTERPRISE" not in playground_route
    playground_fallback = (
        fallback_root / "voice_playground" / "VoicePlayground.tsx"
    ).read_text(encoding="utf-8")
    blind_test_fallback = (
        fallback_root / "voice_playground" / "BlindTestForm.tsx"
    ).read_text(encoding="utf-8")
    assert "EnterpriseUpgrade" in playground_fallback
    assert 'feature="voice_playground"' in playground_fallback
    assert "EnterpriseUpgrade" in blind_test_fallback
    assert 'feature="voice_playground"' in blind_test_fallback


def test_public_walkthrough_requires_enterprise_build():
    source = (
        REPO_ROOT / "frontend" / "src" / "context" / "WalkthroughContext.tsx"
    ).read_text(encoding="utf-8")
    assert "VITE_IS_ENTERPRISE" in source

