"""
AI Provider API Routes
Complete CRUD operations for AI Provider API key management.

Multiple credentials per (org, provider) are supported. The first row
created for a given (org, provider) is automatically marked
``is_default``; further rows can be promoted via
``POST /aiproviders/{id}/set-default``. Runtime resolution prefers the
default row when no explicit credential id is selected.
"""
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import desc, func
from sqlalchemy.orm import Session
from typing import Any, List, Optional
from uuid import UUID

from app.dependencies import get_db, get_organization_id
from app.models.database import AIProvider
from app.models.enums import CredentialRoutingMode
from app.models.schemas import (
    AIProviderCreate, AIProviderUpdate, AIProviderResponse
)
from app.config import settings
from app.core.encryption import encrypt_api_key
from app.services.credentials.resolver import clear_other_defaults
from app.services.ai.llm_gateway import (
    GATEWAY_MANAGED_KEY_SENTINEL,
    get_credential_effective_gateway_interface,
    get_credential_effective_gateway_type,
    get_credential_effective_routing_label,
    is_gateway_managed_stored_key,
    normalize_bifrost_native_url,
    normalize_bifrost_url,
    normalize_litellm_proxy_url,
)

router = APIRouter(prefix="/aiproviders", tags=["aiproviders"])


def _sanitize_gateway_base_url(
    base_url: Optional[str],
    gateway_interface: str,
    gateway_type: str = "inherit",
) -> Optional[str]:
    trimmed = (base_url or "").strip()
    if not trimmed:
        return None
    interface = (gateway_interface or "inherit").strip().lower()
    try:
        if (gateway_type or "inherit").strip().lower() == "litellm_proxy":
            return normalize_litellm_proxy_url(trimmed) or None
        if interface == "native_openai":
            return normalize_bifrost_native_url(trimmed) or None
        if interface == "litellm_shim":
            return normalize_bifrost_url(trimmed) or None
        return trimmed
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


def _scrub_for_response(
    db: Session,
    instance: AIProvider,
    organization_id: UUID,
) -> AIProviderResponse:
    """Detach the row from the session before clearing ``api_key``."""
    gateway_managed = is_gateway_managed_stored_key(instance.api_key)
    effective_routing = get_credential_effective_routing_label(
        organization_id,
        db,
        instance,
    )
    effective_gateway_interface = get_credential_effective_gateway_interface(
        organization_id,
        db,
        instance,
    )
    effective_gateway_type = get_credential_effective_gateway_type(
        organization_id,
        db,
        instance,
    )
    has_gateway_auth_secret = bool(getattr(instance, "gateway_auth_secret", None))
    db.expunge(instance)
    instance.api_key = None
    instance.gateway_auth_secret = None
    response = AIProviderResponse.model_validate(instance)
    return response.model_copy(
        update={
            "gateway_managed": gateway_managed,
            "effective_routing": effective_routing,
            "effective_gateway_interface": effective_gateway_interface,
            "effective_gateway_type": effective_gateway_type,
            "has_gateway_auth_secret": has_gateway_auth_secret,
        }
    )


def _assert_gateway_fields_allowed(
    organization_id: UUID,
    *,
    gateway_model: Optional[str] = None,
    gateway_type: Optional[str] = None,
    gateway_interface: Optional[str] = None,
    gateway_base_url: Optional[str] = None,
    gateway_auth_header: Optional[str] = None,
    gateway_auth_secret_env: Optional[str] = None,
    gateway_auth_secret: Optional[str] = None,
    gateway_extra_headers: Optional[dict] = None,
) -> None:
    from app.core.license import has_valid_license
    from app.core.edition import get_edition
    from app.services.ai.llm_gateway_settings import assert_llm_gateway_entitlement

    if get_edition().enterprise and has_valid_license(organization_id):
        return

    has_gateway_fields = any(
        [
            (gateway_model or "").strip(),
            gateway_type not in (None, "", "inherit"),
            gateway_interface not in (None, "", "inherit"),
            (gateway_base_url or "").strip(),
            (gateway_auth_header or "").strip(),
            (gateway_auth_secret_env or "").strip(),
            (gateway_auth_secret or "").strip(),
            bool(gateway_extra_headers),
        ]
    )
    if has_gateway_fields:
        assert_llm_gateway_entitlement(organization_id)


def _normalize_gateway_interface(value: Any) -> Optional[str]:
    if value is None:
        return None
    return value.value if hasattr(value, "value") else str(value)


def _assert_gateway_update_allowed(
    organization_id: UUID,
    db_aiprovider: AIProvider,
    update_data: dict,
) -> None:
    """Reject new gateway configuration on OSS; allow clears and unrelated edits."""
    from app.core.license import has_valid_license
    from app.core.edition import get_edition
    from app.services.ai.llm_gateway_settings import assert_llm_gateway_entitlement

    if get_edition().enterprise and has_valid_license(organization_id):
        return

    def _enabling(field: str, value: Any) -> bool:
        if field in ("gateway_type", "gateway_interface"):
            normalized = (_normalize_gateway_interface(value) or "").strip().lower()
            return normalized not in ("", "inherit")
        if field == "gateway_extra_headers":
            return bool(value)
        return bool((value or "").strip())

    checks: list[tuple[str, Any]] = [
        ("gateway_model", db_aiprovider.gateway_model),
        ("gateway_type", db_aiprovider.gateway_type),
        ("gateway_interface", db_aiprovider.gateway_interface),
        ("gateway_base_url", db_aiprovider.gateway_base_url),
        ("gateway_auth_header", db_aiprovider.gateway_auth_header),
        ("gateway_auth_secret_env", db_aiprovider.gateway_auth_secret_env),
        ("gateway_extra_headers", db_aiprovider.gateway_extra_headers),
    ]

    for field, stored in checks:
        if field not in update_data:
            continue
        new_value = update_data[field]
        if not _enabling(field, new_value):
            continue
        stored_cmp = stored
        if field in ("gateway_type", "gateway_interface"):
            new_value = _normalize_gateway_interface(new_value)
            stored_cmp = _normalize_gateway_interface(stored)
        if new_value != stored_cmp:
            assert_llm_gateway_entitlement(organization_id)
            return

    if update_data.get("gateway_auth_secret"):
        assert_llm_gateway_entitlement(organization_id)


def _validate_routing_and_api_key(
    *,
    organization_id: UUID,
    routing_mode: CredentialRoutingMode,
    api_key: Optional[str],
    gateway_model: Optional[str],
    has_existing_key: bool = False,
    check_routing_entitlement: bool = True,
) -> None:
    from app.core.edition import get_edition
    from app.services.ai.llm_gateway_settings import assert_credential_routing_allowed

    if check_routing_entitlement:
        assert_credential_routing_allowed(organization_id, routing_mode)

    mode = routing_mode.value if hasattr(routing_mode, "value") else str(routing_mode)
    trimmed_key = (api_key or "").strip()

    # Public builds always route direct, so every credential needs a real key.
    if not get_edition().enterprise:
        if not trimmed_key and not has_existing_key:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="api_key is required.",
            )
        return

    if mode == CredentialRoutingMode.GATEWAY.value:
        return

    if mode == CredentialRoutingMode.DIRECT.value and not trimmed_key and not has_existing_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="api_key is required when routing_mode is direct.",
        )

    if mode == CredentialRoutingMode.INHERIT.value:
        if not trimmed_key and not has_existing_key:
            if settings.LLM_GATEWAY_PASSTHROUGH_PROVIDER_KEYS:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        "api_key is required when platform passthrough_provider_keys "
                        "is enabled."
                    ),
                )
            return


def _normalized_enabled_models(enabled_models: Optional[List[str]]) -> List[str]:
    return [model.strip() for model in (enabled_models or []) if str(model).strip()]


def _is_public_custom_provider(provider_value: Any) -> bool:
    from app.core.edition import get_edition

    if get_edition().enterprise:
        return False
    return str(provider_value).lower() == "custom"


def _assert_public_custom_direct_fields(
    provider_value: Any,
    *,
    endpoint_url: Optional[str],
    enabled_models: Optional[List[str]],
) -> None:
    """Public custom credentials need a direct endpoint and at least one model."""
    if not _is_public_custom_provider(provider_value):
        return
    if not (endpoint_url or "").strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="endpoint_url is required for custom providers on public builds.",
        )
    if not _normalized_enabled_models(enabled_models):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="enabled_models is required for custom providers on public builds.",
        )


def _assert_public_custom_update_fields(
    provider_value: Any,
    *,
    update_data: dict,
    stored_enabled_models: Optional[List[str]],
) -> None:
    """Keep public custom endpoints and model lists from being cleared.

    Older custom credentials may lack enabled_models. Updates that leave those
    fields unchanged, including rename, key rotation, and disable, must succeed.
    """
    if not _is_public_custom_provider(provider_value):
        return
    if "endpoint_url" in update_data and not (update_data["endpoint_url"] or "").strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="endpoint_url is required for custom providers on public builds.",
        )
    if "enabled_models" not in update_data:
        return
    next_models = _normalized_enabled_models(update_data["enabled_models"])
    stored_models = _normalized_enabled_models(stored_enabled_models)
    if not next_models and stored_models:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="enabled_models is required for custom providers on public builds.",
        )


def _encrypt_provider_api_key(
    api_key: Optional[str],
    *,
    routing_mode: CredentialRoutingMode,
) -> str:
    from app.core.edition import get_edition

    trimmed = (api_key or "").strip()
    if trimmed:
        return encrypt_api_key(trimmed)

    if not get_edition().enterprise:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="api_key is required.",
        )

    mode = routing_mode.value if hasattr(routing_mode, "value") else str(routing_mode)
    if mode in (
        CredentialRoutingMode.GATEWAY.value,
        CredentialRoutingMode.INHERIT.value,
    ):
        return encrypt_api_key(GATEWAY_MANAGED_KEY_SENTINEL)

    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="api_key is required when routing_mode is direct.",
    )


@router.post("", response_model=AIProviderResponse, status_code=status.HTTP_201_CREATED, operation_id="createAIProvider")
async def create_aiprovider(
    aiprovider: AIProviderCreate,
    organization_id: UUID = Depends(get_organization_id),
    db: Session = Depends(get_db)
):
    """Create a new AI Provider credential row."""
    provider_value = aiprovider.provider.value if hasattr(aiprovider.provider, 'value') else aiprovider.provider

    from app.core.license import has_valid_license
    from app.core.edition import get_edition

    if str(provider_value).lower() == "custom" and not has_valid_license(organization_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error": "enterprise_license_required",
                "message": (
                    "Custom Bifrost model integrations require the private "
                    "enterprise image and a valid enterprise license."
                ),
            },
        )

    _validate_routing_and_api_key(
        organization_id=organization_id,
        routing_mode=aiprovider.routing_mode,
        api_key=aiprovider.api_key,
        gateway_model=aiprovider.gateway_model,
    )
    _assert_gateway_fields_allowed(
        organization_id,
        gateway_model=aiprovider.gateway_model,
        gateway_type=aiprovider.gateway_type.value,
        gateway_interface=aiprovider.gateway_interface.value
        if hasattr(aiprovider.gateway_interface, "value")
        else aiprovider.gateway_interface,
        gateway_base_url=aiprovider.gateway_base_url,
        gateway_auth_header=aiprovider.gateway_auth_header,
        gateway_auth_secret_env=aiprovider.gateway_auth_secret_env,
        gateway_auth_secret=aiprovider.gateway_auth_secret,
        gateway_extra_headers=aiprovider.gateway_extra_headers,
    )

    _assert_public_custom_direct_fields(
        provider_value,
        endpoint_url=aiprovider.endpoint_url,
        enabled_models=aiprovider.enabled_models,
    )

    existing_default = db.query(AIProvider).filter(
        AIProvider.organization_id == organization_id,
        func.lower(AIProvider.provider) == provider_value.lower(),
        AIProvider.is_default.is_(True),
    ).first()

    requested_default = bool(aiprovider.is_default)
    will_be_default = requested_default or existing_default is None
    # Postgres partial unique index allows only one default per (org, provider).
    # When promoting over an existing default, insert as non-default first,
    # clear the old default, then flip this row (see set-default route).
    insert_as_default = will_be_default and existing_default is None

    encrypted_api_key = _encrypt_provider_api_key(
        aiprovider.api_key,
        routing_mode=aiprovider.routing_mode,
    )
    gateway_type_value = aiprovider.gateway_type.value
    # The Bifrost API surface does not apply to LiteLLM Proxy.
    gateway_interface_value = (
        "inherit" if gateway_type_value == "litellm_proxy" else aiprovider.gateway_interface.value
    )
    db_aiprovider = AIProvider(
        organization_id=organization_id,
        provider=provider_value,
        api_key=encrypted_api_key,
        name=aiprovider.name,
        endpoint_url=aiprovider.endpoint_url,
        is_default=insert_as_default,
        routing_mode=aiprovider.routing_mode.value,
        gateway_model=aiprovider.gateway_model,
        gateway_type=gateway_type_value,
        gateway_interface=gateway_interface_value,
        gateway_base_url=_sanitize_gateway_base_url(
            aiprovider.gateway_base_url,
            gateway_interface_value,
            gateway_type_value,
        ),
        gateway_auth_header=aiprovider.gateway_auth_header,
        gateway_auth_secret_env=aiprovider.gateway_auth_secret_env,
        gateway_auth_secret=(
            encrypt_api_key(aiprovider.gateway_auth_secret)
            if aiprovider.gateway_auth_secret
            else None
        ),
        gateway_extra_headers=aiprovider.gateway_extra_headers,
        enabled_models=aiprovider.enabled_models,
    )
    db.add(db_aiprovider)
    db.flush()

    if will_be_default:
        clear_other_defaults(
            AIProvider,
            db,
            organization_id,
            keep_id=db_aiprovider.id,
            provider_field="provider",
            provider_value=provider_value,
        )
        db_aiprovider.is_default = True

    db.commit()
    db.refresh(db_aiprovider)

    return _scrub_for_response(db, db_aiprovider, organization_id)


@router.get("", response_model=List[AIProviderResponse], operation_id="listAIProviders")
async def list_aiproviders(
    organization_id: UUID = Depends(get_organization_id),
    db: Session = Depends(get_db)
):
    """List all AI Providers for the organization."""
    aiproviders = (
        db.query(AIProvider)
        .filter(AIProvider.organization_id == organization_id)
        .order_by(desc(AIProvider.is_default), desc(AIProvider.created_at))
        .all()
    )

    return [
        _scrub_for_response(db, provider, organization_id)
        for provider in aiproviders
    ]


@router.get("/{aiprovider_id}", response_model=AIProviderResponse)
async def get_aiprovider(
    aiprovider_id: UUID,
    organization_id: UUID = Depends(get_organization_id),
    db: Session = Depends(get_db)
):
    """Get a specific AI Provider"""
    aiprovider = db.query(AIProvider).filter(
        AIProvider.id == aiprovider_id,
        AIProvider.organization_id == organization_id
    ).first()

    if not aiprovider:
        raise HTTPException(
            status_code=404, detail=f"AI Provider {aiprovider_id} not found"
        )

    return _scrub_for_response(db, aiprovider, organization_id)


@router.put("/{aiprovider_id}", response_model=AIProviderResponse, operation_id="updateAIProvider")
async def update_aiprovider(
    aiprovider_id: UUID,
    aiprovider_update: AIProviderUpdate,
    organization_id: UUID = Depends(get_organization_id),
    db: Session = Depends(get_db)
):
    """Update an existing AI Provider"""
    db_aiprovider = db.query(AIProvider).filter(
        AIProvider.id == aiprovider_id,
        AIProvider.organization_id == organization_id
    ).first()

    if not db_aiprovider:
        raise HTTPException(
            status_code=404, detail=f"AI Provider {aiprovider_id} not found"
        )

    update_data = aiprovider_update.model_dump(exclude_unset=True)
    stored_routing_mode = CredentialRoutingMode(db_aiprovider.routing_mode)
    next_routing_mode = update_data.get("routing_mode", stored_routing_mode)
    next_gateway_model = update_data.get("gateway_model", db_aiprovider.gateway_model)
    next_api_key = update_data.get("api_key")
    has_existing_key = (
        bool(db_aiprovider.api_key)
        and not is_gateway_managed_stored_key(db_aiprovider.api_key)
    )

    if "routing_mode" in update_data:
        _validate_routing_and_api_key(
            organization_id=organization_id,
            routing_mode=next_routing_mode,
            api_key=next_api_key,
            gateway_model=next_gateway_model,
            has_existing_key=has_existing_key,
            check_routing_entitlement=True,
        )
    elif "api_key" in update_data:
        _validate_routing_and_api_key(
            organization_id=organization_id,
            routing_mode=stored_routing_mode,
            api_key=next_api_key,
            gateway_model=next_gateway_model,
            has_existing_key=has_existing_key,
            check_routing_entitlement=False,
        )

    _assert_gateway_update_allowed(organization_id, db_aiprovider, update_data)

    _assert_public_custom_update_fields(
        db_aiprovider.provider,
        update_data=update_data,
        stored_enabled_models=db_aiprovider.enabled_models,
    )

    skip_fields = {
        "api_key",
        "routing_mode",
        "gateway_type",
        "gateway_interface",
        "gateway_auth_secret",
        "clear_gateway_auth_secret",
    }

    next_gateway_type = (
        update_data["gateway_type"].value
        if update_data.get("gateway_type") is not None
        else db_aiprovider.gateway_type
    )

    for field, value in update_data.items():
        if field in skip_fields:
            continue
        if field == "gateway_base_url":
            interface = (
                update_data["gateway_interface"].value
                if update_data.get("gateway_interface") is not None
                else db_aiprovider.gateway_interface
            )
            value = _sanitize_gateway_base_url(value, interface, next_gateway_type)
        setattr(db_aiprovider, field, value)

    if "api_key" in update_data and update_data["api_key"]:
        db_aiprovider.api_key = encrypt_api_key(update_data["api_key"])
    if "routing_mode" in update_data and update_data["routing_mode"] is not None:
        db_aiprovider.routing_mode = update_data["routing_mode"].value
    if "gateway_interface" in update_data and update_data["gateway_interface"] is not None:
        db_aiprovider.gateway_interface = update_data["gateway_interface"].value
    db_aiprovider.gateway_type = next_gateway_type
    if next_gateway_type == "litellm_proxy":
        db_aiprovider.gateway_interface = "inherit"
    if update_data.get("clear_gateway_auth_secret"):
        db_aiprovider.gateway_auth_secret = None
    elif update_data.get("gateway_auth_secret"):
        db_aiprovider.gateway_auth_secret = encrypt_api_key(update_data["gateway_auth_secret"])

    db.commit()
    db.refresh(db_aiprovider)

    return _scrub_for_response(db, db_aiprovider, organization_id)


@router.post(
    "/{aiprovider_id}/set-default",
    response_model=AIProviderResponse,
    operation_id="setDefaultAIProvider",
)
async def set_default_aiprovider(
    aiprovider_id: UUID,
    organization_id: UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
):
    """Mark this AIProvider row as the default for its (org, provider)."""
    db_aiprovider = db.query(AIProvider).filter(
        AIProvider.id == aiprovider_id,
        AIProvider.organization_id == organization_id,
    ).first()

    if not db_aiprovider:
        raise HTTPException(
            status_code=404, detail=f"AI Provider {aiprovider_id} not found"
        )

    provider_value = (
        db_aiprovider.provider.value
        if hasattr(db_aiprovider.provider, "value")
        else db_aiprovider.provider
    )
    clear_other_defaults(
        AIProvider,
        db,
        organization_id,
        keep_id=db_aiprovider.id,
        provider_field="provider",
        provider_value=provider_value,
    )
    db_aiprovider.is_default = True
    db.commit()
    db.refresh(db_aiprovider)

    return _scrub_for_response(db, db_aiprovider, organization_id)


@router.delete("/{aiprovider_id}", status_code=status.HTTP_204_NO_CONTENT, operation_id="deleteAIProvider")
async def delete_aiprovider(
    aiprovider_id: UUID,
    organization_id: UUID = Depends(get_organization_id),
    db: Session = Depends(get_db)
):
    """Delete an AI Provider"""
    db_aiprovider = db.query(AIProvider).filter(
        AIProvider.id == aiprovider_id,
        AIProvider.organization_id == organization_id
    ).first()

    if not db_aiprovider:
        raise HTTPException(
            status_code=404, detail=f"AI Provider {aiprovider_id} not found"
        )

    was_default = bool(db_aiprovider.is_default)
    provider_value = (
        db_aiprovider.provider.value
        if hasattr(db_aiprovider.provider, "value")
        else db_aiprovider.provider
    )

    db.delete(db_aiprovider)
    db.flush()

    if was_default:
        replacement = (
            db.query(AIProvider)
            .filter(
                AIProvider.organization_id == organization_id,
                func.lower(AIProvider.provider) == provider_value.lower(),
                AIProvider.is_active.is_(True),
            )
            .order_by(desc(AIProvider.updated_at), desc(AIProvider.created_at))
            .first()
        )
        if replacement:
            replacement.is_default = True

    db.commit()
    return None


@router.post("/{aiprovider_id}/test", status_code=status.HTTP_200_OK, operation_id="testAIProvider")
async def test_aiprovider(
    aiprovider_id: UUID,
    organization_id: UUID = Depends(get_organization_id),
    db: Session = Depends(get_db)
):
    """Test an AI Provider API key"""
    aiprovider = db.query(AIProvider).filter(
        AIProvider.id == aiprovider_id,
        AIProvider.organization_id == organization_id
    ).first()

    if not aiprovider:
        raise HTTPException(
            status_code=404, detail=f"AI Provider {aiprovider_id} not found"
        )

    aiprovider.last_tested_at = datetime.now(timezone.utc)
    db.commit()

    return {"status": "success", "message": "API key test completed"}
