"""Pydantic schemas for request/response validation."""

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator, validator
import re
from typing import Optional, List, Dict, Any, Literal
from datetime import date, datetime
from uuid import UUID
from app.models.enums import (
    EvaluationType, EvaluationStatus, EvaluatorResultStatus, RoleEnum, InvitationStatus,
    LanguageEnum, CallTypeEnum, CallMediumEnum, ChatConnectionTypeEnum, ChatEvalModeEnum, SimulationMediumEnum, GenderEnum, AccentEnum, BackgroundNoiseEnum,
    BackgroundNoiseSourceEnum,
    IntegrationPlatform, ModelProvider, CredentialRoutingMode, GatewayInterfaceMode, GatewayTypeMode, VoiceBundleType, TestAgentConversationStatus,
    MetricType, MetricCategory, MetricTrigger, CallRecordingStatus, AlertDataSource, AlertMetricType, AlertAggregation,
    AlertOperator, AlertNotifyFrequency, AlertStatus, AlertHistoryStatus, CronJobStatus,
    CallImportStatus, CallImportRowStatus, CallImportParameterType,
)



# Audio File Schemas
class AudioFileBase(BaseModel):
    """Base audio file schema."""

    filename: str
    format: str


class AudioFileCreate(AudioFileBase):
    """Schema for audio file creation."""

    file_size: int
    duration: Optional[float] = None
    sample_rate: Optional[int] = None
    channels: Optional[int] = None


class AudioFileResponse(AudioFileBase):
    """Schema for audio file response."""

    id: UUID
    file_size: int
    duration: Optional[float] = None
    sample_rate: Optional[int] = None
    channels: Optional[int] = None
    uploaded_at: datetime

    model_config = ConfigDict(from_attributes=True)


# Evaluation Schemas
class EvaluationCreate(BaseModel):
    """Schema for creating an evaluation."""

    audio_id: UUID
    reference_text: Optional[str] = None
    evaluation_type: EvaluationType
    model_name: Optional[str] = Field(None, description="Model to use for evaluation")
    metrics: Optional[List[str]] = Field(
        default=["wer", "latency"], description="Metrics to calculate"
    )

    @field_validator("metrics")
    @classmethod
    def validate_metrics(cls, v):
        """Validate metrics list."""
        allowed_metrics = ["wer", "cer", "latency", "quality_score", "rtf"]
        if v:
            invalid = [m for m in v if m not in allowed_metrics]
            if invalid:
                raise ValueError(f"Invalid metrics: {invalid}")
        return v


class EvaluationResponse(BaseModel):
    """Schema for evaluation response."""

    id: UUID
    audio_id: UUID
    reference_text: Optional[str] = None
    evaluation_type: EvaluationType
    model_name: Optional[str] = None
    status: EvaluationStatus
    metrics_requested: Optional[List[str]] = None
    created_at: datetime
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    error_message: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class EvaluationStatusResponse(BaseModel):
    """Schema for evaluation status response."""

    id: UUID
    status: EvaluationStatus
    created_at: datetime
    completed_at: Optional[datetime] = None
    error_message: Optional[str] = None


# Evaluation Result Schemas
class EvaluationResultResponse(BaseModel):
    """Schema for evaluation result response."""

    evaluation_id: UUID
    status: EvaluationStatus
    transcript: Optional[str] = None
    metrics: Dict[str, Any]
    processing_time: Optional[float] = None
    model_used: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class MetricsResponse(BaseModel):
    """Schema for metrics breakdown."""

    evaluation_id: UUID
    metrics: Dict[str, Any]
    processing_time: Optional[float] = None


# Comparison Schema
class ComparisonRequest(BaseModel):
    """Schema for comparing multiple evaluations."""

    evaluation_ids: List[UUID] = Field(..., min_length=2, description="At least 2 evaluation IDs to compare")


class ComparisonResponse(BaseModel):
    """Schema for comparison results."""

    evaluations: List[EvaluationResultResponse]
    comparison_metrics: Dict[str, Any]


# API Key Schemas
class APIKeyCreate(BaseModel):
    """Schema for creating API key."""

    name: Optional[str] = None


class APIKeyResponse(BaseModel):
    """Schema for API key response."""

    id: UUID
    key: str
    name: Optional[str] = None
    is_active: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# Generic Response Schemas
class MessageResponse(BaseModel):
    """Generic message response."""

    message: str


class ErrorResponse(BaseModel):
    """Error response schema."""

    detail: str

# ============================================
# VAIOPS SCHEMAS - Voice AI Ops
# ============================================

# Enums moved to enums.py





# Test agent template schemas (defined before AgentCreate/AgentUpdate)
class TestPromptSectionResponse(BaseModel):
    """One canonical section of a generated test agent prompt."""
    key: str
    title: str
    content: str


class TestAgentFirstMessageResponse(BaseModel):
    """Who speaks first on production vs test caller sides."""
    production_mode: str
    production_message: Optional[str] = None
    caller_mode: str
    caller_message: Optional[str] = None


class TestAgentTemplateResponse(BaseModel):
    """Structured test agent template stored on agents."""
    sections: List[TestPromptSectionResponse]
    first_message: TestAgentFirstMessageResponse


class TestAgentTemplateInput(BaseModel):
    """Structured test agent template for create/update."""
    sections: List[TestPromptSectionResponse]
    first_message: TestAgentFirstMessageResponse


# Agent Schemas
class AgentCreate(BaseModel):
    """Schema for creating a new agent"""
    name: str = Field(..., min_length=1, max_length=255)
    phone_number: Optional[str] = None
    language: LanguageEnum = LanguageEnum.ENGLISH
    description: str = Field(..., min_length=1)
    call_type: CallTypeEnum = CallTypeEnum.OUTBOUND
    call_medium: CallMediumEnum = CallMediumEnum.PHONE_CALL
    telephony_phone_number_id: Optional[UUID] = None
    voice_bundle_id: Optional[UUID] = Field(
        None,
        description="Required for voice agents; optional for chat (use main_llm_* instead)",
    )
    chat_connection_type: Optional[ChatConnectionTypeEnum] = None
    main_llm_provider: Optional[ModelProvider] = None
    main_llm_model: Optional[str] = None
    main_llm_credential_id: Optional[UUID] = None
    main_llm_config: Optional[Dict[str, Any]] = None
    test_llm_provider: Optional[ModelProvider] = None
    test_llm_model: Optional[str] = None
    test_llm_credential_id: Optional[UUID] = None
    test_llm_config: Optional[Dict[str, Any]] = None
    chat_connection_config: Optional[Dict[str, Any]] = None
    chat_eval_mode: Optional[ChatEvalModeEnum] = None
    ai_provider_id: Optional[UUID] = None
    voice_ai_integration_id: Optional[UUID] = None
    voice_ai_agent_id: Optional[str] = None
    provider_prompt: Optional[str] = None
    test_agent_template: Optional[TestAgentTemplateInput] = None
    silence_hangup_secs: int = Field(
        default=15,
        ge=0,
        le=600,
        description="End live calls after this many seconds of silence (0 disables)",
    )
    # Production agent's knowledge bases; the test agent has its own list.
    knowledge_base_ids: Optional[List[UUID]] = None
    test_knowledge_base_ids: Optional[List[UUID]] = None

    @field_validator('phone_number')
    @classmethod
    def phone_number_format(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v != '':
            import re
            if not re.fullmatch(r'[\d+]+', v):
                raise ValueError('Phone number must contain only digits and the + character.')
        return v

    @model_validator(mode='after')
    def validate_phone_number(self):
        """Ensure phone_number is provided when call_medium is phone_call"""
        if self.call_medium == CallMediumEnum.PHONE_CALL and not self.phone_number:
            raise ValueError('phone_number is required when call_medium is phone_call')
        return self

    @model_validator(mode='after')
    def validate_description_for_medium(self):
        if self.call_medium == CallMediumEnum.CHAT:
            prompt = (self.provider_prompt or self.description or "").strip()
            if len(prompt.split()) < 3:
                raise ValueError(
                    "Chat agents require a production prompt (provider_prompt) of at least 3 words."
                )
            if len(self.description.split()) < 3:
                object.__setattr__(self, "description", prompt)
            return self
        if len((self.description or "").split()) < 10:
            raise ValueError("Description must be at least 10 words.")
        return self

    @model_validator(mode='after')
    def validate_voice_or_chat_connection(self):
        if self.call_medium == CallMediumEnum.CHAT:
            conn = self.chat_connection_type or ChatConnectionTypeEnum.INTERNAL_LLM
            object.__setattr__(self, "chat_connection_type", conn)
            prompt = (self.provider_prompt or self.description or "").strip()
            if conn == ChatConnectionTypeEnum.INTERNAL_LLM:
                if not self.main_llm_provider or not (self.main_llm_model or "").strip():
                    if not self.voice_bundle_id:
                        raise ValueError(
                            "Chat agents require main_llm_provider and main_llm_model "
                            "(connection layer), or a legacy voice_bundle_id."
                        )
            elif conn == ChatConnectionTypeEnum.PROVIDER_CHAT:
                if not self.voice_ai_integration_id or not (self.voice_ai_agent_id or "").strip():
                    raise ValueError(
                        "Provider chat requires voice_ai_integration_id and voice_ai_agent_id."
                    )
                if len(prompt.split()) < 3:
                    raise ValueError("Provider chat requires a production prompt (provider_prompt).")
            elif conn == ChatConnectionTypeEnum.CUSTOMER_API:
                cfg = self.chat_connection_config or {}
                if not (cfg.get("api_base_url") or "").strip():
                    raise ValueError("Customer API chat requires chat_connection_config.api_base_url.")
                if len(prompt.split()) < 3:
                    raise ValueError("Customer API chat requires a production prompt for eval metadata.")
            elif conn == ChatConnectionTypeEnum.CUSTOMER_WEBSOCKET:
                cfg = self.chat_connection_config or {}
                if not (cfg.get("websocket_url") or "").strip():
                    raise ValueError(
                        "Customer WebSocket chat requires chat_connection_config.websocket_url."
                    )
                if len(prompt.split()) < 3:
                    raise ValueError("Customer WebSocket chat requires a production prompt.")
            elif conn == ChatConnectionTypeEnum.MESSAGING_CHANNELS:
                cfg = self.chat_connection_config or {}
                channel = (cfg.get("messaging_channel") or "").strip().lower()
                if channel not in ("whatsapp", "sms"):
                    raise ValueError(
                        "Messaging chat requires chat_connection_config.messaging_channel "
                        "(whatsapp or sms)."
                    )
                if len(prompt.split()) < 3:
                    raise ValueError("Messaging chat requires a production prompt.")
            else:
                raise ValueError(f"Unsupported chat connection type '{conn.value}'.")
            return self
        if not self.voice_bundle_id:
            raise ValueError("voice_bundle_id is required for voice agents")
        return self

    model_config = ConfigDict(json_schema_extra={
            "example": {
                "name": "Customer Support Bot",
                "phone_number": "+1234567890",
                "language": "en",
                "description": "A customer support bot that handles inquiries about orders, returns, and general questions",
                "call_type": "outbound",
                "voice_bundle_id": "123e4567-e89b-12d3-a456-426614174000",
                "voice_ai_integration_id": "123e4567-e89b-12d3-a456-426614174001",
                "voice_ai_agent_id": "agent_abc123"
            }
        })


class AgentUpdate(BaseModel):
    """Schema for updating an agent"""
    name: Optional[str] = None
    phone_number: Optional[str] = None
    language: Optional[LanguageEnum] = None
    description: Optional[str] = None
    call_type: Optional[CallTypeEnum] = None
    call_medium: Optional[CallMediumEnum] = None
    telephony_phone_number_id: Optional[UUID] = None
    voice_bundle_id: Optional[UUID] = None
    chat_connection_type: Optional[ChatConnectionTypeEnum] = None
    main_llm_provider: Optional[ModelProvider] = None
    main_llm_model: Optional[str] = None
    main_llm_credential_id: Optional[UUID] = None
    main_llm_config: Optional[Dict[str, Any]] = None
    test_llm_provider: Optional[ModelProvider] = None
    test_llm_model: Optional[str] = None
    test_llm_credential_id: Optional[UUID] = None
    test_llm_config: Optional[Dict[str, Any]] = None
    chat_connection_config: Optional[Dict[str, Any]] = None
    chat_eval_mode: Optional[ChatEvalModeEnum] = None
    voice_ai_integration_id: Optional[UUID] = None
    voice_ai_agent_id: Optional[str] = None
    provider_prompt: Optional[str] = None
    test_agent_template: Optional[TestAgentTemplateInput] = None
    prompt_variables: Optional[Dict[str, str]] = None
    silence_hangup_secs: Optional[int] = Field(default=None, ge=0, le=600)
    knowledge_base_ids: Optional[List[UUID]] = None
    test_knowledge_base_ids: Optional[List[UUID]] = None

    @model_validator(mode='after')
    def validate_voice_config(self):
        """Validate voice configuration - both voice_bundle_id and voice_ai_integration_id can be provided independently"""
        voice_bundle = self.voice_bundle_id
        voice_ai_integration = self.voice_ai_integration_id
        
        # If voice_ai_integration_id is provided, voice_ai_agent_id must also be provided
        if voice_ai_integration and not self.voice_ai_agent_id:
            raise ValueError('voice_ai_agent_id is required when voice_ai_integration_id is provided.')
        
        return self
    
    @model_validator(mode='after')
    def validate_phone_number(self):
        """Ensure phone_number is provided when call_medium is phone_call"""
        # Only validate if call_medium is being set to phone_call
        if self.call_medium == CallMediumEnum.PHONE_CALL and not self.phone_number:
            # If phone_number is not being updated, we need to check existing value
            # This will be handled in the route
            pass
        return self



class PreviewIntegrationAgentPromptRequest(BaseModel):
    """Fetch a provider agent prompt before an EfficientAI agent exists."""
    voice_ai_agent_id: str = Field(..., min_length=1)
    agent_channel: Optional[Literal["voice", "chat"]] = None




class PreviewIntegrationAgentPromptResponse(BaseModel):
    provider_prompt: str




class AgentPhoneAssignmentConflict(BaseModel):
    """Another agent already owns this phone number."""
    agent_id: UUID
    agent_name: str
    phone_number: str




class AgentPhoneAssignmentCheckResponse(BaseModel):
    """Result of checking whether a phone number is free to assign."""
    available: bool
    phone_number: Optional[str] = None
    conflict: Optional[AgentPhoneAssignmentConflict] = None




class GeneratedScenarioDraftResponse(BaseModel):
    """LLM-generated scenario draft before persistence."""
    name: str
    description: str
    goal: Optional[str] = None




class GenerateProductionPromptRequest(BaseModel):
    """Generate a production system prompt from a short agent brief."""
    agent_name: str = Field(..., min_length=1, max_length=255)
    brief: str = Field(..., min_length=1)
    language: Optional[str] = None
    call_type: Optional[str] = None
    provider: Optional[str] = None
    model: Optional[str] = None
    credential_id: Optional[UUID] = None
    llm_config: Optional[Dict[str, Any]] = None
    additional_context: Optional[str] = None


class GenerateProductionPromptResponse(BaseModel):
    production_prompt: str
    provider: str
    model: str


class GenerateTestPromptRequest(BaseModel):
    """Stage 1: generate foundational test agent prompt from production prompt."""
    production_prompt: str = Field(..., min_length=1)
    agent_name: str = Field(..., min_length=1, max_length=255)
    language: Optional[str] = None
    call_type: Optional[str] = None
    provider: Optional[str] = None
    model: Optional[str] = None
    credential_id: Optional[UUID] = None
    llm_config: Optional[Dict[str, Any]] = None
    additional_context: Optional[str] = None




class GenerateTestPromptResponse(BaseModel):
    sections: List[TestPromptSectionResponse]
    test_agent_prompt: str
    first_message: TestAgentFirstMessageResponse
    test_agent_template: TestAgentTemplateResponse
    provider: str
    model: str




class GenerateScenariosFromPromptRequest(BaseModel):
    """Stage 2: generate scenario drafts from test agent prompt."""
    test_agent_prompt: str = Field(..., min_length=1)
    agent_name: str = Field(..., min_length=1, max_length=255)
    scenario_count: int = Field(default=5, ge=1, le=10)
    language: Optional[str] = None
    call_type: Optional[str] = None
    call_medium: Optional[str] = None
    provider: Optional[str] = None
    model: Optional[str] = None
    credential_id: Optional[UUID] = None
    llm_config: Optional[Dict[str, Any]] = None
    additional_context: Optional[str] = None




class GenerateScenariosFromPromptResponse(BaseModel):
    scenarios: List[GeneratedScenarioDraftResponse]
    provider: str
    model: str




class GenerateTestSetupRequest(BaseModel):
    """Convenience: run stage 1 then stage 2 sequentially."""
    production_prompt: str = Field(..., min_length=1)
    agent_name: str = Field(..., min_length=1, max_length=255)
    scenario_count: int = Field(default=5, ge=1, le=10)
    language: Optional[str] = None
    call_type: Optional[str] = None
    provider: Optional[str] = None
    model: Optional[str] = None
    credential_id: Optional[UUID] = None
    llm_config: Optional[Dict[str, Any]] = None
    additional_context: Optional[str] = None




class GenerateTestSetupResponse(BaseModel):
    sections: List[TestPromptSectionResponse]
    test_agent_prompt: str
    first_message: TestAgentFirstMessageResponse
    test_agent_template: TestAgentTemplateResponse
    scenarios: List[GeneratedScenarioDraftResponse]
    provider: str
    model: str



class AgentResponse(BaseModel):
    """Schema for agent response"""
    id: UUID
    agent_id: Optional[str] = None
    name: str
    phone_number: Optional[str] = None
    language: LanguageEnum
    description: Optional[str]
    call_type: CallTypeEnum
    call_medium: CallMediumEnum
    telephony_phone_number_id: Optional[UUID] = None
    voice_bundle_id: Optional[UUID]
    chat_connection_type: Optional[ChatConnectionTypeEnum] = None
    main_llm_provider: Optional[ModelProvider] = None
    main_llm_model: Optional[str] = None
    main_llm_credential_id: Optional[UUID] = None
    main_llm_config: Optional[Dict[str, Any]] = None
    test_llm_provider: Optional[ModelProvider] = None
    test_llm_model: Optional[str] = None
    test_llm_credential_id: Optional[UUID] = None
    test_llm_config: Optional[Dict[str, Any]] = None
    chat_connection_config: Optional[Dict[str, Any]] = None
    chat_eval_mode: Optional[ChatEvalModeEnum] = None
    ai_provider_id: Optional[UUID]
    voice_ai_integration_id: Optional[UUID]
    voice_ai_agent_id: Optional[str]
    provider_prompt: Optional[str] = None
    test_agent_template: Optional[TestAgentTemplateResponse] = None
    prompt_variables: Optional[Dict[str, str]] = None
    silence_hangup_secs: int = Field(
        default=15,
        ge=0,
        le=600,
        description="End live calls after this many seconds of silence (0 disables)",
    )
    provider_prompt_synced_at: Optional[datetime] = None
    knowledge_base_ids: List[UUID] = Field(default_factory=list)
    test_knowledge_base_ids: List[UUID] = Field(default_factory=list)
    is_favorite: bool = False
    created_at: datetime
    updated_at: datetime

    @field_validator('language', mode='before')
    @classmethod
    def convert_language(cls, v):
        """Convert string to LanguageEnum (handles uppercase DB values like ENGLISH -> en)."""
        if v is None:
            return None
        if isinstance(v, str):
            v_lower = v.lower()
            # Map old uppercase names to new values
            language_map = {'english': 'en', 'spanish': 'es', 'french': 'fr', 'german': 'de', 
                          'chinese': 'zh', 'japanese': 'ja', 'hindi': 'hi', 'arabic': 'ar'}
            if v_lower in language_map:
                return LanguageEnum(language_map[v_lower])
            try:
                return LanguageEnum(v_lower)
            except ValueError:
                for enum_member in LanguageEnum:
                    if enum_member.name == v or enum_member.value == v:
                        return enum_member
                raise ValueError(f"Invalid LanguageEnum value: {v}")
        return v

    @field_validator('call_type', mode='before')
    @classmethod
    def convert_call_type(cls, v):
        """Convert string to CallTypeEnum (handles uppercase DB values)."""
        if v is None:
            return None
        if isinstance(v, str):
            v_lower = v.lower()
            try:
                return CallTypeEnum(v_lower)
            except ValueError:
                for enum_member in CallTypeEnum:
                    if enum_member.name == v or enum_member.value == v:
                        return enum_member
                raise ValueError(f"Invalid CallTypeEnum value: {v}")
        return v

    @field_validator('call_medium', mode='before')
    @classmethod
    def convert_call_medium(cls, v):
        """Convert string to CallMediumEnum (handles uppercase DB values)."""
        if v is None:
            return None
        if isinstance(v, str):
            v_lower = v.lower()
            try:
                return CallMediumEnum(v_lower)
            except ValueError:
                for enum_member in CallMediumEnum:
                    if enum_member.name == v or enum_member.value == v:
                        return enum_member
                raise ValueError(f"Invalid CallMediumEnum value: {v}")
        return v

    @field_validator("chat_connection_config", mode="after")
    @classmethod
    def mask_chat_connection_secrets(cls, value):
        from app.services.agents.chat_connection_config_store import (
            mask_chat_connection_config_for_response,
        )

        return mask_chat_connection_config_for_response(value)

    model_config = ConfigDict(from_attributes=True)


# Persona Schemas
class PersonaCreate(BaseModel):
    """Schema for creating a new persona (TTS provider-tied voice identity)"""
    name: str = Field(..., min_length=1, max_length=255)
    simulation_medium: Optional[SimulationMediumEnum] = None
    gender: GenderEnum = GenderEnum.NEUTRAL
    tts_provider: Optional[str] = None
    tts_voice_id: Optional[str] = None
    tts_voice_name: Optional[str] = None
    is_custom: bool = False
    description: Optional[str] = None
    tts_config: Optional[Dict[str, Any]] = None
    llm_temperature: Optional[float] = Field(None, ge=0.0, le=2.0)
    llm_max_tokens: Optional[int] = Field(None, gt=0, le=8192)
    response_delay_ms: Optional[int] = Field(None, ge=0, le=10000)
    max_turns: Optional[int] = Field(None, ge=1, le=100)
    allow_interruptions: Optional[bool] = None
    background_noise_source: BackgroundNoiseSourceEnum = BackgroundNoiseSourceEnum.NONE
    background_noise_preset: Optional[str] = None
    background_noise_volume: Optional[float] = Field(None, ge=0.05, le=0.60)
    background_noise_asset_id: Optional[UUID] = None

    @model_validator(mode="after")
    def validate_tts_config(self):
        from app.services.personas.persona_tts_config import validate_persona_tts_config

        validate_persona_tts_config(self.tts_provider, self.tts_config)
        return self

    @model_validator(mode="after")
    def validate_simulation_medium(self):
        from app.services.personas.persona_simulation_medium import (
            infer_simulation_medium_from_fields,
            validate_persona_medium_fields,
        )

        medium = infer_simulation_medium_from_fields(
            explicit=self.simulation_medium,
            tts_provider=self.tts_provider,
        )
        validate_persona_medium_fields(simulation_medium=medium, tts_provider=self.tts_provider)
        object.__setattr__(self, "simulation_medium", medium)
        return self

    @model_validator(mode="after")
    def validate_ambient_fields(self):
        from app.services.personas.persona_ambient_noise import validate_persona_ambient_fields

        validated = validate_persona_ambient_fields(
            source=self.background_noise_source.value,
            preset=self.background_noise_preset,
            volume=self.background_noise_volume,
            s3_key=None,
            asset_id=self.background_noise_asset_id,
        )
        if validated["background_noise_source"] == BackgroundNoiseSourceEnum.CUSTOM.value:
            if not self.background_noise_asset_id:
                raise ValueError(
                    "Select an uploaded ambient bed from the Environment tab or upload one under Background Noise"
                )
        self.background_noise_source = BackgroundNoiseSourceEnum(validated["background_noise_source"])
        self.background_noise_preset = validated["background_noise_preset"]
        self.background_noise_volume = validated["background_noise_volume"]
        self.background_noise_asset_id = validated["background_noise_asset_id"]
        return self


class PersonaUpdate(BaseModel):
    """Schema for updating a persona"""
    name: Optional[str] = None
    simulation_medium: Optional[SimulationMediumEnum] = None
    gender: Optional[GenderEnum] = None
    tts_provider: Optional[str] = None
    tts_voice_id: Optional[str] = None
    tts_voice_name: Optional[str] = None
    is_custom: Optional[bool] = None
    description: Optional[str] = None
    tts_config: Optional[Dict[str, Any]] = None
    llm_temperature: Optional[float] = Field(None, ge=0.0, le=2.0)
    llm_max_tokens: Optional[int] = Field(None, gt=0, le=8192)
    response_delay_ms: Optional[int] = Field(None, ge=0, le=10000)
    max_turns: Optional[int] = Field(None, ge=1, le=100)
    allow_interruptions: Optional[bool] = None
    background_noise_source: Optional[BackgroundNoiseSourceEnum] = None
    background_noise_preset: Optional[str] = None
    background_noise_volume: Optional[float] = Field(None, ge=0.05, le=0.60)
    background_noise_asset_id: Optional[UUID] = None

    @model_validator(mode="after")
    def validate_tts_config(self):
        from app.services.personas.persona_tts_config import validate_persona_tts_config

        if self.tts_config is not None:
            validate_persona_tts_config(self.tts_provider, self.tts_config)
        return self


class PersonaResponse(BaseModel):
    """Schema for persona response"""
    id: UUID
    name: str
    simulation_medium: str = SimulationMediumEnum.VOICE.value
    gender: str
    tts_provider: Optional[str] = None
    tts_voice_id: Optional[str] = None
    tts_voice_name: Optional[str] = None
    is_custom: bool = False
    description: Optional[str] = None
    tts_config: Optional[Dict[str, Any]] = None
    llm_temperature: Optional[float] = None
    llm_max_tokens: Optional[int] = None
    response_delay_ms: Optional[int] = None
    max_turns: Optional[int] = None
    allow_interruptions: Optional[bool] = None
    background_noise_source: str = BackgroundNoiseSourceEnum.NONE.value
    background_noise_preset: Optional[str] = None
    background_noise_volume: Optional[float] = None
    background_noise_s3_key: Optional[str] = None
    background_noise_asset_id: Optional[UUID] = None
    created_at: datetime
    updated_at: datetime

    @field_validator('gender', mode='before')
    @classmethod
    def convert_gender(cls, v):
        if v is None:
            return "neutral"
        if isinstance(v, str):
            return v.lower()
        if hasattr(v, 'value'):
            return v.value
        return v

    model_config = ConfigDict(from_attributes=True)


class AmbientNoiseAssetResponse(BaseModel):
    id: UUID
    name: str
    s3_key: str
    original_filename: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AmbientNoiseAssetUpdateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)


class PersonaCloneRequest(BaseModel):
    """Schema for cloning a persona"""
    name: Optional[str] = None


# Scenario Schemas

class AgentPromptSourcesResponse(BaseModel):
    """Prompt texts from an agent that can seed a persona description."""
    agent_id: UUID
    agent_name: str
    test_agent_prompt: str
    agent_prompt: str




class GeneratePersonaPromptRequest(BaseModel):
    """Generate a persona caller prompt from an agent prompt via LLM."""
    agent_id: UUID
    source: str = Field(default="auto", pattern="^(test_agent|agent|auto)$")
    persona_name: Optional[str] = Field(None, max_length=255)
    persona_gender: Optional[str] = None
    additional_context: Optional[str] = None
    provider: Optional[str] = None
    model: Optional[str] = None
    credential_id: Optional[UUID] = None
    llm_config: Optional[Dict[str, Any]] = None




class GeneratePersonaPromptResponse(BaseModel):
    persona_prompt: str
    source_used: str
    provider: str
    model: str


# Scenario Schemas

class ExpectedToolCall(BaseModel):
    """One tool-use expectation checked on simulation trials."""
    tool: str = Field(..., min_length=1, max_length=255)
    args_contains: Dict[str, str] = Field(default_factory=dict)
    min_calls: int = Field(1, ge=1, le=50)
    max_calls: Optional[int] = Field(None, ge=0, le=50)
    must_succeed: bool = False
    forbidden: bool = False
    # Returned instead of running the tool (simulations only).
    mock_response: Optional[Any] = None


class ScenarioCreate(BaseModel):
    """Schema for creating a new scenario"""
    name: str = Field(..., min_length=1, max_length=255)
    agent_id: Optional[UUID] = None
    description: Optional[str] = None
    required_info: Dict[str, str] = Field(default_factory=dict)
    expected_tool_calls: Optional[List[ExpectedToolCall]] = None


class ScenarioUpdate(BaseModel):
    """Schema for updating a scenario"""
    name: Optional[str] = None
    agent_id: Optional[UUID] = None
    description: Optional[str] = None
    required_info: Optional[Dict[str, str]] = None
    expected_tool_calls: Optional[List[ExpectedToolCall]] = None


class ScenarioResponse(BaseModel):
    """Schema for scenario response"""
    id: UUID
    name: str
    agent_id: Optional[UUID]
    description: Optional[str]
    required_info: Dict[str, str]
    expected_tool_calls: Optional[List[ExpectedToolCall]] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


# Knowledge base schemas

class KnowledgeBaseCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    embedding_provider: Optional[str] = None
    embedding_model: Optional[str] = None
    embedding_credential_id: Optional[UUID] = None


class KnowledgeBaseUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    description: Optional[str] = None
    status: Optional[str] = None
    embedding_provider: Optional[str] = None
    embedding_model: Optional[str] = None
    embedding_credential_id: Optional[UUID] = None


class EmbeddingModelOption(BaseModel):
    id: str
    label: str


class EmbeddingProviderOption(BaseModel):
    id: str
    label: str
    suggested_models: List[EmbeddingModelOption] = Field(default_factory=list)


class EmbeddingConfigHelpResponse(BaseModel):
    default_provider: str
    default_model: str
    required_dimensions: int
    providers: List[EmbeddingProviderOption] = Field(default_factory=list)


class KnowledgeDocumentPagePreview(BaseModel):
    page: Optional[int] = None
    text: str


class KnowledgeDocumentViewResponse(BaseModel):
    knowledge_base_id: UUID
    knowledge_base_name: str
    document_id: UUID
    view_mode: str
    original_filename: Optional[str] = None
    content_type: Optional[str] = None
    text_content: Optional[str] = None
    pages: Optional[List[KnowledgeDocumentPagePreview]] = None
    page_count: Optional[int] = None


class KnowledgeDocumentResponse(BaseModel):
    id: UUID
    knowledge_base_id: UUID
    source_type: str
    original_filename: Optional[str] = None
    content_type: Optional[str] = None
    byte_size: Optional[int] = None
    status: str
    error_text: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class KnowledgeBaseSummaryResponse(BaseModel):
    id: UUID
    name: str
    description: Optional[str] = None
    embedding_provider: str = "openai"
    embedding_model: str = "text-embedding-3-small"
    embedding_credential_id: Optional[UUID] = None
    status: str
    document_count: int = 0
    ready_document_count: int = 0
    failed_document_count: int = 0
    linked_agent_count: int = 0
    created_at: datetime
    updated_at: datetime


class KnowledgeBaseDetailResponse(BaseModel):
    id: UUID
    name: str
    description: Optional[str] = None
    embedding_provider: str = "openai"
    embedding_model: str = "text-embedding-3-small"
    embedding_credential_id: Optional[UUID] = None
    status: str
    documents: List[KnowledgeDocumentResponse] = Field(default_factory=list)
    linked_agent_count: int = 0
    created_at: datetime
    updated_at: datetime


# ============================================
# IAM & USER SCHEMAS
# ============================================

# User Schemas
class UserCreate(BaseModel):
    """Schema for creating a user."""
    email: str = Field(..., description="User email address")
    name: Optional[str] = None
    password: Optional[str] = None  # Optional for invitation-based signup


class UserUpdate(BaseModel):
    """Schema for updating user profile."""
    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None


class UserResponse(BaseModel):
    """Schema for user response."""
    id: UUID
    email: str
    name: Optional[str]
    first_name: Optional[str]
    last_name: Optional[str]
    is_active: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class OrganizationMemberResponse(BaseModel):
    """Schema for organization member response."""
    id: UUID
    user_id: UUID
    organization_id: UUID
    role: RoleEnum
    joined_at: datetime
    user: UserResponse  # Include user details

    model_config = ConfigDict(from_attributes=True)


# Invitation Schemas
class InvitationCreate(BaseModel):
    """Schema for creating an invitation."""
    email: str = Field(..., description="Email address of the user to invite")
    role: RoleEnum = RoleEnum.READER
    workspace_ids: List[UUID] = Field(
        ...,
        min_length=1,
        description="Workspaces the invitee will be added to when they accept.",
    )


class InvitationResponse(BaseModel):
    """Schema for invitation response."""
    id: UUID
    organization_id: UUID
    email: str
    role: RoleEnum
    status: InvitationStatus
    expires_at: datetime
    created_at: datetime
    organization_name: Optional[str] = None  # Include organization name
    workspace_ids: List[UUID] = Field(default_factory=list)
    workspace_names: List[str] = Field(default_factory=list)
    invite_path: Optional[str] = None
    invite_url: Optional[str] = None

    @field_validator('role', mode='before')
    @classmethod
    def convert_role(cls, v):
        """Convert string to RoleEnum (handles uppercase DB values)."""
        if v is None:
            return None
        if isinstance(v, str):
            v_lower = v.lower()
            try:
                return RoleEnum(v_lower)
            except ValueError:
                for enum_member in RoleEnum:
                    if enum_member.name == v or enum_member.value == v:
                        return enum_member
                raise ValueError(f"Invalid RoleEnum value: {v}")
        return v

    @field_validator('status', mode='before')
    @classmethod
    def convert_status(cls, v):
        """Convert string to InvitationStatus (handles uppercase DB values)."""
        if v is None:
            return None
        if isinstance(v, str):
            v_lower = v.lower()
            try:
                return InvitationStatus(v_lower)
            except ValueError:
                for enum_member in InvitationStatus:
                    if enum_member.name == v or enum_member.value == v:
                        return enum_member
                raise ValueError(f"Invalid InvitationStatus value: {v}")
        return v

    model_config = ConfigDict(from_attributes=True)


class InvitationUpdate(BaseModel):
    """Schema for updating invitation (accept/decline)."""
    token: str


class RoleUpdate(BaseModel):
    """Schema for updating user role in organization."""
    role: RoleEnum


# Profile Schemas
class ProfileResponse(BaseModel):
    """Schema for user profile response."""
    id: UUID
    email: str
    name: Optional[str]
    first_name: Optional[str]
    last_name: Optional[str]
    created_at: datetime
    organizations: List[dict] = Field(default_factory=list)  # List of org memberships

    model_config = ConfigDict(from_attributes=True)


# ============================================
# INTEGRATION SCHEMAS
# ============================================

class IntegrationCreate(BaseModel):
    """Schema for creating an integration."""
    platform: IntegrationPlatform
    api_key: str = Field(..., description="Private API key for the platform")
    public_key: Optional[str] = Field(None, description="Optional public API key (e.g. for Vapi)")
    api_base_url: Optional[str] = Field(
        None,
        description="Optional ElevenLabs API origin for data-residency stacks (https host only)",
    )
    name: Optional[str] = Field(None, description="Optional friendly name for the integration")
    routing_mode: CredentialRoutingMode = Field(
        CredentialRoutingMode.INHERIT,
        description="LLM routing preference: inherit org default, force gateway, or direct API key.",
    )
    is_default: Optional[bool] = Field(
        None,
        description=(
            "Mark this credential as the default for the (org, platform). "
            "If omitted and no default exists yet, this row becomes the default."
        ),
    )
    settings: Optional[Dict[str, Any]] = Field(
        None,
        description="Platform-specific settings. Langfuse uses project_id and region.",
    )


class IntegrationUpdate(BaseModel):
    """Schema for updating an integration."""
    name: Optional[str] = None
    api_key: Optional[str] = None
    public_key: Optional[str] = None
    api_base_url: Optional[str] = None
    is_active: Optional[bool] = None
    routing_mode: Optional[CredentialRoutingMode] = None
    settings: Optional[Dict[str, Any]] = None


class IntegrationResponse(BaseModel):
    """Schema for integration response."""
    id: UUID
    organization_id: UUID
    platform: IntegrationPlatform
    name: Optional[str]
    public_key: Optional[str] = None
    api_base_url: Optional[str] = None
    is_active: bool
    is_default: bool = False
    routing_mode: CredentialRoutingMode = CredentialRoutingMode.INHERIT
    effective_routing: Literal["inherit", "direct", "gateway", "bifrost", "litellm_proxy"] = "inherit"
    created_at: datetime
    updated_at: datetime
    last_tested_at: Optional[datetime] = None
    settings: Dict[str, Any] = Field(default_factory=dict)
    # Note: api_key is NOT included in response for security

    @field_validator('platform', mode='before')
    @classmethod
    def convert_platform(cls, v):
        """Convert string to IntegrationPlatform enum if needed (handles uppercase DB values)."""
        if v is None:
            return None
        if isinstance(v, str):
            # Try lowercase first (enum value)
            v_lower = v.lower()
            try:
                return IntegrationPlatform(v_lower)
            except ValueError:
                # Try to find by enum name (uppercase)
                for enum_member in IntegrationPlatform:
                    if enum_member.name == v or enum_member.value == v:
                        return enum_member
                raise ValueError(f"Invalid IntegrationPlatform value: {v}")
        return v

    @field_validator('routing_mode', mode='before')
    @classmethod
    def convert_routing_mode(cls, v):
        if v is None:
            return CredentialRoutingMode.INHERIT
        if isinstance(v, str):
            try:
                return CredentialRoutingMode(v.lower())
            except ValueError:
                return CredentialRoutingMode.INHERIT
        return v

    model_config = ConfigDict(from_attributes=True)


class IntegrationVoiceAgentListItem(BaseModel):
    id: str
    name: str


class ListIntegrationVoiceAgentsResponse(BaseModel):
    agents: List[IntegrationVoiceAgentListItem]
    platform: str
    cached: bool
    truncated: bool
    list_supported: bool
    message: Optional[str] = None


# ============================================
# DATA SOURCES SCHEMAS
# ============================================

class S3ConnectionTest(BaseModel):
    """Schema for testing S3 connection."""
    bucket_name: str
    region: str = "us-east-1"
    access_key_id: str
    secret_access_key: str
    endpoint_url: Optional[str] = None


class S3ConnectionTestResponse(BaseModel):
    """Schema for S3 connection test response."""
    success: bool
    message: str
    bucket_name: Optional[str] = None


class S3FileInfo(BaseModel):
    """Schema for S3 file information."""
    key: str
    filename: str
    size: int
    last_modified: str


class S3ListFilesResponse(BaseModel):
    """Schema for listing S3 files response."""
    files: List[S3FileInfo]
    total: int
    prefix: Optional[str] = None


class S3FolderInfo(BaseModel):
    """Schema for S3 folder information."""
    name: str
    path: str


class S3BrowseResponse(BaseModel):
    """Schema for browsing S3 folders within an organization."""
    folders: List[S3FolderInfo]
    files: List[S3FileInfo]
    current_path: str
    organization_id: str


class S3UploadResponse(BaseModel):
    """Schema for S3 upload response."""
    key: str
    bucket: str
    file_id: UUID
    message: str


# AIProvider Schemas
_MAX_GATEWAY_EXTRA_HEADERS = 20


def _validate_gateway_extra_headers(
    value: Optional[Dict[str, Any]],
) -> Optional[Dict[str, str]]:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("gateway_extra_headers must be a JSON object of string keys and values.")
    if len(value) > _MAX_GATEWAY_EXTRA_HEADERS:
        raise ValueError(
            f"gateway_extra_headers supports at most {_MAX_GATEWAY_EXTRA_HEADERS} headers."
        )
    normalized: Dict[str, str] = {}
    for raw_key, raw_val in value.items():
        key = str(raw_key).strip()
        if not key:
            raise ValueError("gateway_extra_headers keys must be non-empty strings.")
        if len(key) > 64 or any(ch.isspace() for ch in key):
            raise ValueError(f"Invalid gateway header name: {key!r}")
        if raw_val is None:
            raise ValueError(f"gateway_extra_headers[{key!r}] must be a string value.")
        val = str(raw_val).strip()
        if not val:
            raise ValueError(f"gateway_extra_headers[{key!r}] must be a non-empty string.")
        if len(val) > 1024 or "\n" in val or "\r" in val:
            raise ValueError(f"gateway_extra_headers[{key!r}] value is invalid.")
        normalized[key] = val
    return normalized or None


class AIProviderCreate(BaseModel):
    """Schema for creating an AI Provider."""
    provider: ModelProvider
    api_key: Optional[str] = Field(
        None,
        description=(
            "Provider API key. Optional when routing via gateway with "
            "gateway-managed credentials (passthrough_provider_keys: false)."
        ),
    )
    name: Optional[str] = None
    routing_mode: CredentialRoutingMode = Field(
        CredentialRoutingMode.INHERIT,
        description="LLM routing preference: inherit org default, force gateway, or direct API key.",
    )
    gateway_model: Optional[str] = Field(
        None,
        min_length=1,
        max_length=255,
        description="Bifrost custom model ID sent when routing via gateway.",
    )
    gateway_type: GatewayTypeMode = Field(
        GatewayTypeMode.INHERIT,
        description="Gateway backend: inherit org default, Bifrost, or LiteLLM Proxy.",
    )
    gateway_interface: GatewayInterfaceMode = Field(
        GatewayInterfaceMode.INHERIT,
        description="Bifrost API surface: inherit org default, LiteLLM shim, or native OpenAI-compatible.",
    )
    gateway_base_url: Optional[str] = Field(
        None,
        max_length=512,
        description="Optional per-credential Bifrost/gateway base URL override.",
    )
    gateway_auth_header: Optional[str] = Field(
        None,
        max_length=64,
        description="Auth header name for Bifrost (default x-bf-vk).",
    )
    gateway_auth_secret_env: Optional[str] = Field(
        None,
        max_length=128,
        description="Environment variable name holding the gateway auth secret.",
    )
    gateway_auth_secret: Optional[str] = Field(
        None,
        description="Inline gateway auth secret (encrypted at rest). Alternative to env var.",
    )
    gateway_extra_headers: Optional[Dict[str, str]] = Field(
        None,
        description="Arbitrary HTTP headers sent with gateway-routed LiteLLM calls.",
    )
    enabled_models: Optional[List[str]] = Field(
        None,
        description=(
            "Allowlisted model names for this credential. "
            "Null or empty means all catalog models for the provider."
        ),
    )
    is_default: Optional[bool] = Field(
        None,
        description=(
            "Mark this credential as the default for the (org, provider). "
            "If omitted and no default exists yet, this row becomes the default."
        ),
    )
    endpoint_url: Optional[str] = Field(
        None,
        description="Provider endpoint URL (required for Azure OpenAI).",
    )

    @field_validator("api_key")
    @classmethod
    def validate_api_key(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        trimmed = v.strip()
        return trimmed or None

    @field_validator("endpoint_url")
    @classmethod
    def validate_endpoint_url(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        trimmed = v.strip()
        return trimmed or None

    @field_validator("gateway_model")
    @classmethod
    def validate_gateway_model(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        trimmed = v.strip()
        return trimmed or None

    @field_validator("gateway_base_url")
    @classmethod
    def validate_gateway_base_url(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        trimmed = v.strip()
        return trimmed or None

    @field_validator("gateway_auth_header")
    @classmethod
    def validate_gateway_auth_header(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        trimmed = v.strip()
        if not trimmed:
            return None
        if len(trimmed) > 64 or any(ch.isspace() for ch in trimmed):
            raise ValueError("gateway_auth_header must be a single non-empty header name.")
        return trimmed

    @field_validator("gateway_auth_secret_env")
    @classmethod
    def validate_gateway_auth_secret_env(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        trimmed = v.strip()
        if not trimmed:
            return None
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", trimmed):
            raise ValueError(
                "gateway_auth_secret_env must be a valid environment variable name."
            )
        return trimmed

    @field_validator("gateway_auth_secret")
    @classmethod
    def validate_gateway_auth_secret(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        trimmed = v.strip()
        return trimmed or None

    @field_validator("gateway_extra_headers")
    @classmethod
    def validate_gateway_extra_headers(cls, v: Optional[Dict[str, Any]]) -> Optional[Dict[str, str]]:
        return _validate_gateway_extra_headers(v)

    @field_validator("enabled_models")
    @classmethod
    def validate_enabled_models_create(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        if v is None:
            return None
        seen: set[str] = set()
        out: list[str] = []
        for item in v:
            name = str(item).strip()
            if not name or name in seen:
                continue
            seen.add(name)
            out.append(name)
        return out or None


class AIProviderUpdate(BaseModel):
    """Schema for updating an AI Provider."""
    api_key: Optional[str] = Field(None, min_length=1)
    name: Optional[str] = None
    endpoint_url: Optional[str] = None
    is_active: Optional[bool] = None
    routing_mode: Optional[CredentialRoutingMode] = None
    gateway_model: Optional[str] = Field(None, min_length=1, max_length=255)
    gateway_type: Optional[GatewayTypeMode] = None
    gateway_interface: Optional[GatewayInterfaceMode] = None
    gateway_base_url: Optional[str] = Field(None, max_length=512)
    gateway_auth_header: Optional[str] = Field(None, max_length=64)
    gateway_auth_secret_env: Optional[str] = Field(None, max_length=128)
    gateway_auth_secret: Optional[str] = None
    clear_gateway_auth_secret: bool = False
    gateway_extra_headers: Optional[Dict[str, str]] = None
    enabled_models: Optional[List[str]] = None

    @field_validator("gateway_model")
    @classmethod
    def validate_gateway_model(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        trimmed = v.strip()
        return trimmed or None

    @field_validator("gateway_base_url")
    @classmethod
    def validate_gateway_base_url_update(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        trimmed = v.strip()
        return trimmed or None

    @field_validator("gateway_auth_header")
    @classmethod
    def validate_gateway_auth_header_update(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        trimmed = v.strip()
        if not trimmed:
            return None
        if len(trimmed) > 64 or any(ch.isspace() for ch in trimmed):
            raise ValueError("gateway_auth_header must be a single non-empty header name.")
        return trimmed

    @field_validator("gateway_auth_secret_env")
    @classmethod
    def validate_gateway_auth_secret_env_update(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        trimmed = v.strip()
        if not trimmed:
            return None
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", trimmed):
            raise ValueError(
                "gateway_auth_secret_env must be a valid environment variable name."
            )
        return trimmed

    @field_validator("gateway_auth_secret")
    @classmethod
    def validate_gateway_auth_secret_update(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        trimmed = v.strip()
        return trimmed or None

    @field_validator("gateway_extra_headers")
    @classmethod
    def validate_gateway_extra_headers_update(
        cls, v: Optional[Dict[str, Any]]
    ) -> Optional[Dict[str, str]]:
        return _validate_gateway_extra_headers(v)

    @field_validator("enabled_models")
    @classmethod
    def validate_enabled_models_update(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        if v is None:
            return None
        seen: set[str] = set()
        out: list[str] = []
        for item in v:
            name = str(item).strip()
            if not name or name in seen:
                continue
            seen.add(name)
            out.append(name)
        return out or None


class AIProviderResponse(BaseModel):
    """Schema for AI Provider response."""
    id: UUID
    provider: ModelProvider
    api_key: Optional[str] = None  # Will be None in response for security
    name: Optional[str]
    endpoint_url: Optional[str] = None
    is_active: bool
    is_default: bool = False
    routing_mode: CredentialRoutingMode = CredentialRoutingMode.INHERIT
    gateway_model: Optional[str] = None
    gateway_type: GatewayTypeMode = GatewayTypeMode.INHERIT
    gateway_interface: GatewayInterfaceMode = GatewayInterfaceMode.INHERIT
    gateway_base_url: Optional[str] = None
    gateway_auth_header: Optional[str] = None
    gateway_auth_secret_env: Optional[str] = None
    has_gateway_auth_secret: bool = False
    gateway_extra_headers: Optional[Dict[str, str]] = None
    enabled_models: Optional[List[str]] = None
    gateway_managed: bool = False
    effective_routing: Literal["inherit", "direct", "gateway", "bifrost", "litellm_proxy"] = "inherit"
    effective_gateway_interface: Literal["litellm_shim", "native_openai"] = "litellm_shim"
    effective_gateway_type: Literal["bifrost", "litellm_proxy"] = "bifrost"
    created_at: datetime
    updated_at: datetime
    last_tested_at: Optional[datetime]

    @field_validator('provider', mode='before')
    @classmethod
    def convert_provider(cls, v):
        """Convert string to ModelProvider (handles uppercase DB values)."""
        if v is None:
            return None
        if isinstance(v, str):
            v_lower = v.lower()
            try:
                return ModelProvider(v_lower)
            except ValueError:
                for enum_member in ModelProvider:
                    if enum_member.name == v or enum_member.value == v:
                        return enum_member
                raise ValueError(f"Invalid ModelProvider value: {v}")
        return v

    @field_validator('routing_mode', mode='before')
    @classmethod
    def convert_routing_mode(cls, v):
        if v is None:
            return CredentialRoutingMode.INHERIT
        if isinstance(v, str):
            try:
                return CredentialRoutingMode(v.lower())
            except ValueError:
                return CredentialRoutingMode.INHERIT
        return v
    
    model_config = ConfigDict(from_attributes=True)


class LLMGenerationConfig(BaseModel):
    """User-tunable LLM sampling / generation parameters."""

    temperature: Optional[float] = Field(None, ge=0.0, le=2.0)
    max_tokens: Optional[int] = Field(None, gt=0)
    top_p: Optional[float] = Field(None, ge=0.0, le=1.0)
    top_k: Optional[int] = Field(None, ge=0)
    frequency_penalty: Optional[float] = Field(None, ge=-2.0, le=2.0)
    presence_penalty: Optional[float] = Field(None, ge=-2.0, le=2.0)
    seed: Optional[int] = Field(None, ge=0)

    def to_dict(self) -> Dict[str, Any]:
        """Return only explicitly set fields."""
        return self.model_dump(exclude_none=True)


# VoiceBundle Schemas
class VoiceBundleCreate(BaseModel):
    """Schema for creating a VoiceBundle."""
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    
    # Bundle type: either STT+LLM+TTS or S2S
    bundle_type: VoiceBundleType = Field(default=VoiceBundleType.STT_LLM_TTS)
    
    # STT Configuration - required for STT_LLM_TTS, optional for S2S
    stt_provider: Optional[ModelProvider] = None
    stt_model: Optional[str] = Field(None, min_length=1)
    stt_credential_id: Optional[UUID] = Field(
        None,
        description=(
            "Optional explicit AIProvider/Integration row id to use for STT. "
            "When omitted the resolver picks the default credential for stt_provider."
        ),
    )
    
    # LLM Configuration - required for STT_LLM_TTS, optional for S2S
    llm_provider: Optional[ModelProvider] = None
    llm_model: Optional[str] = Field(None, min_length=1)
    llm_temperature: Optional[float] = Field(None, ge=0.0, le=2.0)
    llm_max_tokens: Optional[int] = Field(None, gt=0)
    llm_config: Optional[Dict[str, Any]] = None
    llm_credential_id: Optional[UUID] = None
    
    # TTS Configuration - required for STT_LLM_TTS, optional for S2S
    tts_provider: Optional[ModelProvider] = None
    tts_model: Optional[str] = Field(None, min_length=1)
    tts_voice: Optional[str] = None
    tts_config: Optional[Dict[str, Any]] = None
    tts_credential_id: Optional[UUID] = None
    
    # S2S Configuration - required for S2S, optional for STT_LLM_TTS
    s2s_provider: Optional[ModelProvider] = None
    s2s_model: Optional[str] = Field(None, min_length=1)
    s2s_config: Optional[Dict[str, Any]] = None
    s2s_credential_id: Optional[UUID] = None
    
    # Additional metadata
    extra_metadata: Optional[Dict[str, Any]] = None
    
    @model_validator(mode='after')
    def validate_bundle_configuration(self):
        """Validate that required fields are provided based on bundle_type."""
        if self.bundle_type == VoiceBundleType.STT_LLM_TTS:
            if not self.stt_provider or not self.stt_model:
                raise ValueError('STT provider and model are required for STT_LLM_TTS bundle type')
            if not self.llm_provider or not self.llm_model:
                raise ValueError('LLM provider and model are required for STT_LLM_TTS bundle type')
            if not self.tts_provider or not self.tts_model:
                raise ValueError('TTS provider and model are required for STT_LLM_TTS bundle type')
        elif self.bundle_type == VoiceBundleType.S2S:
            if not self.s2s_provider or not self.s2s_model:
                raise ValueError('S2S provider and model are required for S2S bundle type')
        return self


class VoiceBundleUpdate(BaseModel):
    """Schema for updating a VoiceBundle."""
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = None
    
    # Bundle type
    bundle_type: Optional[VoiceBundleType] = None
    
    # STT Configuration
    stt_provider: Optional[ModelProvider] = None
    stt_model: Optional[str] = Field(None, min_length=1)
    stt_credential_id: Optional[UUID] = None
    
    # LLM Configuration
    llm_provider: Optional[ModelProvider] = None
    llm_model: Optional[str] = Field(None, min_length=1)
    llm_temperature: Optional[float] = Field(None, ge=0.0, le=2.0)
    llm_max_tokens: Optional[int] = Field(None, gt=0)
    llm_config: Optional[Dict[str, Any]] = None
    llm_credential_id: Optional[UUID] = None
    
    # TTS Configuration
    tts_provider: Optional[ModelProvider] = None
    tts_model: Optional[str] = Field(None, min_length=1)
    tts_voice: Optional[str] = None
    tts_config: Optional[Dict[str, Any]] = None
    tts_credential_id: Optional[UUID] = None
    
    # S2S Configuration
    s2s_provider: Optional[ModelProvider] = None
    s2s_model: Optional[str] = Field(None, min_length=1)
    s2s_config: Optional[Dict[str, Any]] = None
    s2s_credential_id: Optional[UUID] = None
    
    # Additional metadata
    extra_metadata: Optional[Dict[str, Any]] = None
    is_active: Optional[bool] = None


class VoiceBundleResponse(BaseModel):
    """Schema for VoiceBundle response."""
    id: UUID
    name: str
    description: Optional[str]
    
    # Bundle type - can be string from DB or enum, validator handles conversion
    bundle_type: VoiceBundleType
    
    @field_validator('bundle_type', mode='before')
    @classmethod
    def convert_bundle_type(cls, v):
        """Convert string to VoiceBundleType enum if needed."""
        if isinstance(v, str):
            try:
                return VoiceBundleType(v)
            except ValueError:
                # Try to find by value
                for enum_member in VoiceBundleType:
                    if enum_member.value == v:
                        return enum_member
                raise ValueError(f"Invalid bundle_type value: {v}")
        return v
    
    @field_validator('stt_provider', 'llm_provider', 'tts_provider', 's2s_provider', mode='before')
    @classmethod
    def convert_model_provider(cls, v):
        """Convert string to ModelProvider enum if needed (handles uppercase DB values)."""
        if v is None:
            return None
        if isinstance(v, str):
            # Try lowercase first (enum value)
            v_lower = v.lower()
            try:
                return ModelProvider(v_lower)
            except ValueError:
                # Try to find by enum name (uppercase)
                for enum_member in ModelProvider:
                    if enum_member.name == v or enum_member.value == v:
                        return enum_member
                raise ValueError(f"Invalid ModelProvider value: {v}")
        return v
    
    # STT Configuration
    stt_provider: Optional[ModelProvider]
    stt_model: Optional[str]
    stt_credential_id: Optional[UUID] = None
    
    # LLM Configuration
    llm_provider: Optional[ModelProvider]
    llm_model: Optional[str]
    llm_temperature: Optional[float]
    llm_max_tokens: Optional[int]
    llm_config: Optional[Dict[str, Any]]
    llm_credential_id: Optional[UUID] = None
    
    # TTS Configuration
    tts_provider: Optional[ModelProvider]
    tts_model: Optional[str]
    tts_voice: Optional[str]
    tts_config: Optional[Dict[str, Any]]
    tts_credential_id: Optional[UUID] = None
    
    # S2S Configuration
    s2s_provider: Optional[ModelProvider]
    s2s_model: Optional[str]
    s2s_config: Optional[Dict[str, Any]]
    s2s_credential_id: Optional[UUID] = None
    
    # Additional metadata
    extra_metadata: Optional[Dict[str, Any]]
    is_active: bool
    created_at: datetime
    updated_at: datetime
    created_by: Optional[str]
    
    model_config = ConfigDict(from_attributes=True)


# Test Agent Conversation Schemas
class TestAgentConversationCreate(BaseModel):
    """Schema for creating a new test agent conversation."""
    agent_id: UUID
    persona_id: UUID
    scenario_id: UUID
    voice_bundle_id: UUID
    conversation_metadata: Optional[Dict[str, Any]] = None

    model_config = ConfigDict(json_schema_extra={
            "example": {
                "agent_id": "123e4567-e89b-12d3-a456-426614174000",
                "persona_id": "123e4567-e89b-12d3-a456-426614174001",
                "scenario_id": "123e4567-e89b-12d3-a456-426614174002",
                "voice_bundle_id": "123e4567-e89b-12d3-a456-426614174003"
            }
        })


class TestAgentConversationUpdate(BaseModel):
    """Schema for updating a test agent conversation."""
    status: Optional[str] = None
    live_transcription: Optional[List[Dict[str, Any]]] = None
    full_transcript: Optional[str] = None
    conversation_metadata: Optional[Dict[str, Any]] = None


class TestAgentConversationResponse(BaseModel):
    """Schema for test agent conversation response."""
    id: UUID
    organization_id: UUID
    agent_id: UUID
    persona_id: UUID
    scenario_id: UUID
    voice_bundle_id: UUID
    status: str
    live_transcription: Optional[List[Dict[str, Any]]]
    conversation_audio_key: Optional[str]
    full_transcript: Optional[str]
    started_at: datetime
    ended_at: Optional[datetime]
    duration_seconds: Optional[float]
    conversation_metadata: Optional[Dict[str, Any]]
    created_at: datetime
    updated_at: datetime
    created_by: Optional[str]
    
    model_config = ConfigDict(from_attributes=True)


class ConversationTurn(BaseModel):
    """Schema for a single conversation turn."""
    speaker: str  # "test_agent" or "voice_agent"
    text: str
    timestamp: float  # Time in seconds from start
    audio_segment_key: Optional[str] = None  # S3 key for this segment's audio


# Conversation Evaluation Schemas
class ConversationEvaluationCreate(BaseModel):
    """Schema for creating a conversation evaluation."""
    transcription_id: UUID
    agent_id: UUID
    llm_provider: Optional[ModelProvider] = ModelProvider.OPENAI
    llm_model: Optional[str] = "gpt-4o"
    
    model_config = ConfigDict(json_schema_extra={
            "example": {
                "transcription_id": "123e4567-e89b-12d3-a456-426614174000",
                "agent_id": "123e4567-e89b-12d3-a456-426614174001",
                "llm_provider": "openai",
                "llm_model": "gpt-4o"
            }
        })


class ConversationEvaluationResponse(BaseModel):
    """Schema for conversation evaluation response."""
    id: UUID
    organization_id: UUID
    transcription_id: UUID
    agent_id: UUID
    objective_achieved: bool
    objective_achieved_reason: Optional[str]
    additional_metrics: Optional[Dict[str, Any]]
    overall_score: Optional[float]
    llm_provider: Optional[ModelProvider]
    llm_model: Optional[str]
    created_at: datetime
    updated_at: datetime
    
    model_config = ConfigDict(from_attributes=True)


# Evaluator Schemas
class EvaluatorCreate(BaseModel):
    """Schema for creating an evaluator. Either provide agent_id+persona_id+scenario_id (standard) or metric_ids/custom_prompt (custom)."""
    name: Optional[str] = None
    agent_id: Optional[UUID] = None
    persona_id: Optional[UUID] = None
    scenario_id: Optional[UUID] = None
    custom_prompt: Optional[str] = None
    metric_ids: Optional[List[UUID]] = None
    llm_provider: Optional[ModelProvider] = None
    llm_model: Optional[str] = None
    llm_config: Optional[Dict[str, Any]] = None
    tags: Optional[List[str]] = None


class EvaluatorUpdate(BaseModel):
    """Schema for updating an evaluator."""
    name: Optional[str] = None
    agent_id: Optional[UUID] = None
    persona_id: Optional[UUID] = None
    scenario_id: Optional[UUID] = None
    custom_prompt: Optional[str] = None
    metric_ids: Optional[List[UUID]] = None
    llm_provider: Optional[ModelProvider] = None
    llm_model: Optional[str] = None
    llm_config: Optional[Dict[str, Any]] = None
    tags: Optional[List[str]] = None


class EvaluatorResponse(BaseModel):
    """Schema for evaluator response."""
    id: UUID
    evaluator_id: str
    organization_id: UUID
    name: Optional[str] = None
    agent_id: Optional[UUID] = None
    persona_id: Optional[UUID] = None
    scenario_id: Optional[UUID] = None
    custom_prompt: Optional[str] = None
    metric_ids: Optional[List[UUID]] = None
    llm_provider: Optional[ModelProvider] = None
    llm_model: Optional[str] = None
    llm_config: Optional[Dict[str, Any]] = None
    tags: Optional[List[str]]
    created_at: datetime
    updated_at: datetime
    created_by: Optional[str]

    @field_validator('llm_provider', mode='before')
    @classmethod
    def convert_llm_provider(cls, v):
        """Convert string to ModelProvider (handles uppercase DB values)."""
        if v is None:
            return None
        if isinstance(v, str):
            v_lower = v.lower()
            try:
                return ModelProvider(v_lower)
            except ValueError:
                for enum_member in ModelProvider:
                    if enum_member.name == v or enum_member.value == v:
                        return enum_member
                raise ValueError(f"Invalid ModelProvider value: {v}")
        return v
    
    model_config = ConfigDict(from_attributes=True)


class EvaluatorBulkCreate(BaseModel):
    """Schema for creating multiple evaluators at once."""
    name: Optional[str] = None
    agent_id: UUID
    scenario_id: UUID
    persona_ids: List[UUID]
    tags: Optional[List[str]] = None


class RunEvaluatorsRequest(BaseModel):
    """Schema for running evaluators."""
    evaluator_ids: List[UUID] = Field(..., description="List of evaluator IDs to run")


class RunEvaluatorsResponse(BaseModel):
    """Schema for run evaluators response."""
    task_ids: List[str] = Field(..., description="List of Celery task IDs for tracking")
    evaluator_results: List["EvaluatorResultResponse"] = Field(default_factory=list, description="List of created evaluator results")
    
    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "agent_id": "123e4567-e89b-12d3-a456-426614174000",
                "scenario_id": "123e4567-e89b-12d3-a456-426614174002",
                "persona_ids": [
                    "123e4567-e89b-12d3-a456-426614174001",
                    "123e4567-e89b-12d3-a456-426614174003"
                ],
                "tags": ["test", "production"]
            }
        },
    )


# Metric Schemas
SelectionMode = Literal["single_choice", "multi_label"]


MetricScope = Literal["workspace", "organization"]

# Max length for metric rubric text (description / example) accepted by
# the API (~1 MB of text). DB columns are TEXT or unbounded VARCHAR; this
# cap is validation-only.
METRIC_RUBRIC_TEXT_MAX_LENGTH = 1_000_000



class EvaluatorSuiteCombinationResponse(BaseModel):
    """One agent+persona+scenario combination inside a suite."""
    id: UUID
    evaluator_id: str
    persona_id: Optional[UUID] = None
    persona_name: Optional[str] = None
    scenario_id: Optional[UUID] = None
    scenario_name: Optional[str] = None
    scenario_description: Optional[str] = None
    scenario_required_info: Optional[Any] = None


class EvaluatorSuitePersonaSummary(BaseModel):
    """Persona referenced by a suite combination grid."""
    id: UUID
    name: Optional[str] = None
    tts_provider: Optional[str] = None




class EvaluatorSuiteCreate(BaseModel):
    """Schema for creating an evaluator suite."""
    name: Optional[str] = None
    agent_id: UUID
    persona_id: Optional[UUID] = None
    persona_ids: Optional[List[UUID]] = None
    scenario_ids: List[UUID]
    metric_ids: Optional[List[UUID]] = None
    llm_provider: Optional[ModelProvider] = None
    llm_model: Optional[str] = None
    llm_config: Optional[Dict[str, Any]] = None
    tags: Optional[List[str]] = None
    default_runs_per_combination: int = 1




class EvaluatorSuiteUpdate(BaseModel):
    """Schema for updating an evaluator suite."""
    name: Optional[str] = None
    tags: Optional[List[str]] = None
    default_runs_per_combination: Optional[int] = None
    llm_provider: Optional[ModelProvider] = None
    llm_model: Optional[str] = None
    llm_config: Optional[Dict[str, Any]] = None
    metric_ids: Optional[List[UUID]] = None




class EvaluatorSuiteResponse(BaseModel):
    """Schema for evaluator suite response."""
    id: UUID
    organization_id: UUID
    name: Optional[str] = None
    agent_id: UUID
    persona_id: UUID
    persona_ids: List[UUID] = Field(default_factory=list)
    personas: List[EvaluatorSuitePersonaSummary] = Field(default_factory=list)
    agent_name: Optional[str] = None
    persona_name: Optional[str] = None
    agent_call_type: Optional[str] = None
    agent_call_medium: Optional[str] = None
    voice_bundle_tts_provider: Optional[str] = None
    metric_ids: Optional[List[str]] = None
    llm_provider: Optional[str] = None
    llm_model: Optional[str] = None
    llm_config: Optional[Dict[str, Any]] = None
    tags: Optional[List[str]] = None
    default_runs_per_combination: int = 1
    round_robin_index: int = 0
    is_active: bool = False
    agent_suite_count: int = 1
    combination_count: int = 0
    combinations: List[EvaluatorSuiteCombinationResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
    created_by: Optional[str] = None




class EvaluatorSuiteAddScenariosRequest(BaseModel):
    """Schema for adding scenarios to an existing suite."""
    scenario_ids: List[UUID]


class EvaluatorSuiteAddPersonasRequest(BaseModel):
    """Schema for adding personas to an existing suite."""
    persona_ids: List[UUID]


class EvaluatorSuiteReplacePersonasRequest(BaseModel):
    """Schema for replacing the persona set on an existing suite."""
    persona_ids: List[UUID] = Field(..., min_length=1)




class RunEvaluatorSuiteRequest(BaseModel):
    """Schema for running all combinations in a suite."""
    runs_per_combination: Optional[int] = None
    to_number: Optional[str] = None
    from_number: Optional[str] = None
    twilio_sms_trial_body_template: Optional[str] = None




class RunEvaluatorSuiteResponse(BaseModel):
    """Schema for suite run response."""
    total_runs: int
    task_ids: List[str] = Field(default_factory=list)
    evaluator_results: List["EvaluatorResultResponse"] = Field(default_factory=list)
    phone_call_refs: List[str] = Field(default_factory=list)




class RunNextCombinationRequest(BaseModel):
    """Schema for running the next round-robin combination."""
    from_number: Optional[str] = None




class RunNextCombinationResponse(BaseModel):
    """Schema for round-robin run response."""
    evaluator_id: UUID
    persona_id: Optional[UUID] = None
    persona_name: Optional[str] = None
    scenario_id: Optional[UUID] = None
    scenario_name: str
    combination_index: int
    next_index: int
    evaluator_result_id: Optional[UUID] = None
    result_id: Optional[str] = None
    task_id: Optional[str] = None
    phone_call_ref: Optional[str] = None
    call_short_id: Optional[str] = None




class ChooseNextCombinationResponse(BaseModel):
    """Advance inbound round-robin without initiating a call or evaluation run."""
    evaluator_id: UUID
    persona_id: Optional[UUID] = None
    persona_name: Optional[str] = None
    scenario_id: Optional[UUID] = None
    scenario_name: str
    combination_index: int
    next_index: int


class MetricCreate(BaseModel):
    """Schema for creating a metric.

    Hierarchy:
    - ``parent_metric_id`` set => this is a child sub-metric. ``metric_type``
      is forced to ``boolean`` server-side; ``selection_mode`` must be None.
    - ``selection_mode`` set => this is a parent category metric.
      ``parent_metric_id`` must be None (max depth = 2).

    Scope:
    - ``scope="workspace"`` (default) stamps the metric with the active
      ``X-Workspace-Id`` so it only shows up inside that workspace.
    - ``scope="organization"`` stamps ``workspace_id=NULL`` so the metric
      is visible in every workspace of the org. Children always inherit
      their parent's scope; setting ``scope`` on a child request body is
      ignored server-side.
    """
    name: str
    description: Optional[str] = Field(default=None, max_length=METRIC_RUBRIC_TEXT_MAX_LENGTH)
    # Optional illustrative example surfaced alongside ``description``
    # in the LLM judge's rubric. Today this is mainly populated on
    # child sub-labels (one example per categorization label) but
    # standalone metrics may carry it too without a schema change.
    example: Optional[str] = Field(default=None, max_length=METRIC_RUBRIC_TEXT_MAX_LENGTH)
    metric_type: MetricType = MetricType.RATING
    metric_category: MetricCategory = MetricCategory.QUALITY
    trigger: MetricTrigger = MetricTrigger.ALWAYS
    enabled: bool = True
    metric_origin: str = "custom"
    supported_surfaces: List[str] = ["agent"]
    enabled_surfaces: Optional[List[str]] = None
    custom_data_type: Optional[str] = None
    custom_config: Optional[Dict[str, Any]] = None
    tags: Optional[List[str]] = None
    capture_rationale: Optional[bool] = False
    parent_metric_id: Optional[UUID] = None
    selection_mode: Optional[SelectionMode] = None
    # Only meaningful on multi_label parents; ignored everywhere else.
    # When true, the LLM is invited during call-import evaluation to emit
    # additional candidate sub-labels beyond the user-defined children.
    allow_discovery: bool = False
    # When true, this metric is a "transcript-compare judge": at
    # call-import evaluation time the worker feeds BOTH the production
    # transcript (``call_import_rows.transcript``, CSV-supplied) and
    # the diarised transcript (``call_import_rows.diarised_transcript``,
    # worker-produced) to the LLM as a labeled pair. The parent
    # evaluation's ``transcript_source`` is ignored for these metrics.
    # Mutually exclusive with ``parent_metric_id`` / ``selection_mode``
    # G�� comparison metrics stay standalone so the LLM grouping logic
    # doesn't have to second-guess which prompt template to use within
    # a hierarchy. (Parent-level keyword auto-detection in the worker
    # still routes a categorisation parent through the comparison
    # prompt without setting this flag.)
    compare_transcripts: bool = False
    # When ``"organization"``, the metric is stored with
    # ``workspace_id=NULL`` so it surfaces in every workspace of the
    # caller's org. Default ``"workspace"`` preserves the historical
    # behavior of stamping the metric with the active ``X-Workspace-Id``.
    # Ignored when ``parent_metric_id`` is set (children inherit the
    # parent's scope unconditionally).
    scope: MetricScope = "workspace"
    # Empty or omitted = golden (scored on every scenario). Non-empty = only these scenarios.
    scenario_ids: Optional[List[UUID]] = Field(default=None)
    # Empty or omitted = golden (scored for every agent). Non-empty = only these agents.
    agent_ids: Optional[List[UUID]] = Field(default=None)

    @model_validator(mode='after')
    def validate_compare_transcripts_exclusions(self):
        """Reject body combinations that don't make sense for a
        transcript-compare judge.

        The Metric ORM column accepts the value; the validator just
        prevents the user from accidentally requesting an incoherent
        metric shape (e.g. "compare two transcripts but also live
        inside a categorisation hierarchy" � different prompt
        templates).
        """
        if not self.compare_transcripts:
            return self
        if self.parent_metric_id is not None:
            raise ValueError(
                "Transcript-compare metrics must be standalone: "
                "they cannot be a child sub-metric in this version."
            )
        if self.selection_mode is not None:
            raise ValueError(
                "Transcript-compare metrics must be standalone: "
                "they cannot own children (selection_mode must be "
                "unset) in this version."
            )
        return self

    @model_validator(mode="after")
    def validate_classification_metric(self):
        from app.services.metric_classification_validation import (
            assert_classification_metric_shape,
            is_classification_metric,
        )

        if not is_classification_metric(custom_data_type=self.custom_data_type):
            return self
        normalized = assert_classification_metric_shape(
            custom_data_type=self.custom_data_type,
            custom_config=self.custom_config,
            metric_type=self.metric_type,
            parent_metric_id=self.parent_metric_id,
            selection_mode=self.selection_mode,
            compare_transcripts=bool(self.compare_transcripts),
        )
        self.custom_config = normalized
        self.metric_type = MetricType.TEXT
        return self

    model_config = ConfigDict(json_schema_extra={
            "example": {
                "name": "Professionalism",
                "description": "Measures the professional tone and behavior",
                "metric_type": "rating",
                "trigger": "always",
                "enabled": True
            }
        })


class MetricChildDraft(BaseModel):
    """One child sub-metric in a parent + children atomic create body."""

    name: str = Field(..., max_length=120)
    description: Optional[str] = Field(default=None, max_length=METRIC_RUBRIC_TEXT_MAX_LENGTH)
    # Optional illustrative example for this label. Surfaced alongside
    # ``description`` in the LLM judge's rubric so each label can carry
    # both its definition AND a "what does this look like?" example.
    example: Optional[str] = Field(default=None, max_length=METRIC_RUBRIC_TEXT_MAX_LENGTH)
    enabled: bool = True
    capture_rationale: Optional[bool] = True
    tags: Optional[List[str]] = None


class MetricCreateWithChildren(BaseModel):
    """One-shot create body: a parent metric + N children, atomically.

    Children are persisted as full ``Metric`` rows with
    ``parent_metric_id`` set to the new parent. ``metric_type`` on every
    child is forced to ``boolean`` server-side regardless of what's
    passed in the parent body.
    """

    name: str = Field(..., max_length=120)
    description: Optional[str] = Field(default=None, max_length=METRIC_RUBRIC_TEXT_MAX_LENGTH)
    selection_mode: SelectionMode
    metric_category: MetricCategory = MetricCategory.QUALITY
    enabled: bool = True
    supported_surfaces: List[str] = Field(default_factory=lambda: ["agent"])
    enabled_surfaces: Optional[List[str]] = None
    tags: Optional[List[str]] = None
    # When true on a multi_label parent, allow the LLM to emit candidate
    # labels beyond the listed children at evaluation time. Validator
    # rejects allow_discovery=True on single_choice parents.
    allow_discovery: bool = False
    # Parent-level "Enable LLM Rationale" toggle. When true the LLM
    # judge emits a single rationale string at the parent level
    # (children never carry rationales in hierarchical mode), which the
    # table renders as the "<Parent> - LLM Rationale" column.
    capture_rationale: bool = False
    children: List[MetricChildDraft] = Field(
        default_factory=list,
        description="Child sub-metric labels under this parent.",
    )
    # See ``MetricCreate.scope``. Same semantics: ``"organization"``
    # creates the parent + all children with ``workspace_id=NULL`` so
    # the whole category subtree is shared across every workspace in
    # the org.
    scope: MetricScope = "workspace"
    scenario_ids: Optional[List[UUID]] = Field(default=None)
    agent_ids: Optional[List[UUID]] = Field(default=None)


class MetricUpdate(BaseModel):
    """Schema for updating a metric."""
    name: Optional[str] = None
    description: Optional[str] = Field(default=None, max_length=METRIC_RUBRIC_TEXT_MAX_LENGTH)
    # ``None`` here means "leave unchanged"; pass an empty string to
    # clear a previously stored example.
    example: Optional[str] = Field(default=None, max_length=METRIC_RUBRIC_TEXT_MAX_LENGTH)
    metric_type: Optional[MetricType] = None
    trigger: Optional[MetricTrigger] = None
    enabled: Optional[bool] = None
    metric_origin: Optional[str] = None
    supported_surfaces: Optional[List[str]] = None
    enabled_surfaces: Optional[List[str]] = None
    custom_data_type: Optional[str] = None
    custom_config: Optional[Dict[str, Any]] = None
    tags: Optional[List[str]] = None
    metric_category: Optional[MetricCategory] = None
    capture_rationale: Optional[bool] = None
    selection_mode: Optional[SelectionMode] = None
    allow_discovery: Optional[bool] = None
    # See ``MetricCreate.compare_transcripts``. ``None`` here means
    # "leave unchanged". The route layer enforces mutual exclusion
    # against the row's existing ``parent_metric_id`` /
    # ``selection_mode`` when this is set to True, because the patch
    # body alone doesn't have enough context to validate cross-state.
    compare_transcripts: Optional[bool] = None
    # ``None`` = leave links unchanged; ``[]`` = clear links (golden).
    scenario_ids: Optional[List[UUID]] = None
    agent_ids: Optional[List[UUID]] = None

    @model_validator(mode='after')
    def validate_compare_transcripts_exclusions(self):
        """Reject patch bodies that flip compare_transcripts on while
        ALSO trying to set a conflicting field in the same request.

        Cross-state validation against the persisted row (e.g. "the
        existing metric already has a parent") is done in the
        update route since the schema doesn't have the row in hand.
        """
        if self.compare_transcripts is not True:
            return self
        if self.selection_mode is not None:
            raise ValueError(
                "Transcript-compare metrics must be standalone: "
                "selection_mode must be cleared before enabling "
                "compare_transcripts."
            )
        return self

    @model_validator(mode="after")
    def validate_classification_metric_patch(self):
        from app.services.metric_classification_validation import (
            assert_classification_metric_shape,
            is_classification_metric,
        )

        if not is_classification_metric(custom_data_type=self.custom_data_type):
            return self
        if self.custom_config is None:
            raise ValueError(
                "Updating custom_data_type to classification requires custom_config."
            )
        normalized = assert_classification_metric_shape(
            custom_data_type=self.custom_data_type,
            custom_config=self.custom_config,
            metric_type=self.metric_type,
            parent_metric_id=None,
            selection_mode=self.selection_mode,
            compare_transcripts=bool(self.compare_transcripts),
        )
        self.custom_config = normalized
        if self.metric_type is not None and self.metric_type != MetricType.TEXT:
            raise ValueError("Classification metrics must use metric_type 'text'.")
        return self


class MetricResponse(BaseModel):
    """Schema for metric response.

    ``children`` is populated for parent metrics (those with
    ``selection_mode`` set) and is otherwise an empty list. The list is
    built once at serialization time so callers get a single tree
    structure without follow-up requests.
    """
    id: UUID
    organization_id: UUID
    # ``None`` when the metric is org-shared (``scope == "organization"``).
    # See the ORM ``Metric.workspace_id`` docstring.
    workspace_id: Optional[UUID] = None
    # Computed convenience field so the UI doesn't have to do
    # ``workspace_id == null`` checks everywhere. Always one of
    # ``"workspace"`` or ``"organization"``.
    scope: MetricScope = "workspace"
    name: str
    description: Optional[str]
    # Optional illustrative example. Populated mainly on categorization
    # child labels but surfaced for every metric so the UI can render
    # it uniformly without branching on parent/child shape.
    example: Optional[str] = None
    metric_type: MetricType
    metric_category: MetricCategory = MetricCategory.QUALITY
    trigger: MetricTrigger
    enabled: bool
    is_default: bool
    metric_origin: str
    supported_surfaces: List[str]
    enabled_surfaces: List[str]
    custom_data_type: Optional[str]
    custom_config: Optional[Dict[str, Any]]
    tags: Optional[List[str]]
    capture_rationale: bool = False
    parent_metric_id: Optional[UUID] = None
    selection_mode: Optional[SelectionMode] = None
    allow_discovery: bool = False
    # See ``MetricCreate.compare_transcripts``. Surfaced so the UI can
    # render a "Compare transcripts" badge in the metric picker and
    # know to skip the run's transcript_source toggle for this metric.
    compare_transcripts: bool = False
    scoring_method: str = "llm"
    lifecycle: str = "active"
    promoted_from_draft_at: Optional[datetime] = None
    studio_notes: Optional[str] = None
    children: List["MetricResponse"] = Field(default_factory=list)
    scenario_ids: List[UUID] = Field(default_factory=list)
    agent_ids: List[UUID] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
    created_by: Optional[str]

    @field_validator('metric_type', mode='before')
    @classmethod
    def convert_metric_type(cls, v):
        """Convert string to MetricType (handles uppercase DB values)."""
        if v is None:
            return None
        if isinstance(v, str):
            v_lower = v.lower()
            try:
                return MetricType(v_lower)
            except ValueError:
                for enum_member in MetricType:
                    if enum_member.name == v or enum_member.value == v:
                        return enum_member
                raise ValueError(f"Invalid MetricType value: {v}")
        return v

    @field_validator('trigger', mode='before')
    @classmethod
    def convert_trigger(cls, v):
        """Convert string to MetricTrigger (handles uppercase DB values)."""
        if v is None:
            return None
        if isinstance(v, str):
            v_lower = v.lower()
            try:
                return MetricTrigger(v_lower)
            except ValueError:
                for enum_member in MetricTrigger:
                    if enum_member.name == v or enum_member.value == v:
                        return enum_member
                raise ValueError(f"Invalid MetricTrigger value: {v}")
        return v

    @validator('supported_surfaces', 'enabled_surfaces', pre=True)
    def normalize_surfaces(cls, v):
        if v is None:
            return []
        if isinstance(v, str):
            return [v]
        if isinstance(v, (list, tuple)):
            return [str(item).lower() for item in v if item]
        return []

    @validator('metric_origin', pre=True)
    def normalize_metric_origin(cls, v):
        if v is None:
            return "custom"
        return str(v).lower()

    model_config = ConfigDict(from_attributes=True)


MetricResponse.model_rebuild()


class MetricDraftCreate(MetricCreate):
    """Create a draft metric for Metrics Studio experimentation."""

    studio_notes: Optional[str] = Field(
        default=None,
        description="Optional notes about what this draft is testing.",
    )


class MetricDraftCreateWithChildren(MetricCreateWithChildren):
    """Atomically create a draft parent category metric plus its children."""

    studio_notes: Optional[str] = Field(
        default=None,
        description="Optional notes about what this draft category is testing.",
    )


class MetricPromoteResponse(BaseModel):
    """Response after promoting a draft metric to active."""

    metric: MetricResponse
    promoted_at: datetime


MetricStudioSourceKind = Literal[
    "call_import_row", "call_recording", "evaluator_result"
]


class MetricStudioSourceItem(BaseModel):
    """One call source selected for a Studio run."""

    source_kind: MetricStudioSourceKind
    source_ref: str = Field(
        ...,
        min_length=1,
        description="UUID for import rows / evaluator results; call_short_id for recordings.",
    )
    display_label: Optional[str] = Field(
        default=None,
        max_length=512,
        description="Optional UI label; resolved server-side when omitted.",
    )


class MetricStudioRunCreate(BaseModel):
    """Request body for triggering a Metrics Studio evaluation run."""

    metric_ids: List[UUID] = Field(..., min_length=1)
    sources: List[MetricStudioSourceItem] = Field(..., min_length=1)
    name: Optional[str] = Field(default=None, max_length=255)
    transcript_source: Literal["production", "diarised"] = "diarised"
    llm_provider: Optional[str] = Field(default=None, max_length=50)
    llm_model: Optional[str] = Field(default=None, max_length=100)
    llm_credential_id: Optional[UUID] = None
    llm_config: Optional[Dict[str, Any]] = None
    metric_llm_overrides: Optional[Dict[str, Any]] = None


class MetricStudioRunRetryRequest(BaseModel):
    """Retry failed or selected Studio run results."""

    result_ids: Optional[List[UUID]] = Field(
        default=None,
        description="When omitted, retry all failed results in the run.",
    )


class MetricStudioRunResultResponse(BaseModel):
    """Per-source result row for a Studio run."""

    id: UUID
    run_id: UUID
    source_kind: str
    source_ref: str
    display_label: Optional[str] = None
    source_metadata: Optional[Dict[str, Any]] = None
    status: str
    metric_scores: Dict[str, Any] = Field(default_factory=dict)
    error_message: Optional[str] = None
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class MetricStudioRunResponse(BaseModel):
    """Metrics Studio run summary."""

    id: UUID
    organization_id: UUID
    workspace_id: UUID
    name: Optional[str] = None
    selected_metric_ids: List[str] = Field(default_factory=list)
    selected_metric_groups: Optional[Dict[str, List[str]]] = None
    transcript_source: str
    llm_provider: Optional[str] = None
    llm_model: Optional[str] = None
    status: str
    total_items: int
    completed_items: int
    failed_items: int
    error_message: Optional[str] = None
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class MetricStudioRunListResponse(BaseModel):
    items: List[MetricStudioRunResponse]
    total: int


class MetricStudioRunResultListResponse(BaseModel):
    items: List[MetricStudioRunResultResponse]
    total: int


# Evaluator Result Schemas
class EvaluatorResultCreate(BaseModel):
    """Schema for creating an evaluator result."""
    evaluator_id: UUID
    agent_id: Optional[UUID] = None
    persona_id: Optional[UUID] = None
    scenario_id: Optional[UUID] = None
    name: Optional[str] = None
    duration_seconds: Optional[float] = None
    audio_s3_key: Optional[str] = None


class EvaluatorResultCreateManual(BaseModel):
    """Schema for manually creating an evaluator result from existing audio file."""
    evaluator_id: UUID
    audio_s3_key: str
    duration_seconds: Optional[float] = None


class EvaluatorResultUpdate(BaseModel):
    """Schema for updating an evaluator result."""
    status: Optional[EvaluatorResultStatus] = None
    transcription: Optional[str] = None
    metric_scores: Optional[Dict[str, Any]] = None
    error_message: Optional[str] = None
    duration_seconds: Optional[float] = None



class EvaluatorResultCounts(BaseModel):
    """Rollup counts for evaluator result navigation."""

    total: int = 0
    completed: int = 0
    failed: int = 0
    in_progress: int = 0
    last_run_at: Optional[datetime] = None




class EvaluatorResultsScenarioSummary(BaseModel):
    scenario_id: UUID
    scenario_name: str
    counts: EvaluatorResultCounts




class EvaluatorResultsSuiteSummary(BaseModel):
    suite_id: UUID
    suite_name: Optional[str] = None
    agent_id: UUID
    persona_id: Optional[UUID] = None
    counts: EvaluatorResultCounts
    scenarios: Optional[List["EvaluatorResultsScenarioSummary"]] = None




class EvaluatorResultsAgentSummary(BaseModel):
    agent_id: UUID
    agent_name: str
    counts: EvaluatorResultCounts
    suites: Optional[List[EvaluatorResultsSuiteSummary]] = None




class EvaluatorResultsUnassignedSummary(BaseModel):
    counts: EvaluatorResultCounts
    recent_result_ids: List[str] = Field(default_factory=list)




class EvaluatorResultsOverviewResponse(BaseModel):
    workspace_counts: EvaluatorResultCounts
    agents: List[EvaluatorResultsAgentSummary] = Field(default_factory=list)
    unassigned: EvaluatorResultsUnassignedSummary




class EvaluatorResultListResponse(BaseModel):
    items: List["EvaluatorResultResponse"]
    total: int
    usage_cost_usd: Optional[float] = None



class EvaluatorResultResponse(BaseModel):
    """Schema for evaluator result response."""
    id: UUID
    result_id: str
    organization_id: UUID
    evaluator_id: Optional[UUID] = None  # Optional for playground test results
    agent_id: Optional[UUID] = None  # Nullable for custom evaluators
    persona_id: Optional[UUID] = None  # Optional for playground test results
    scenario_id: Optional[UUID] = None  # Optional for playground test results
    name: Optional[str] = None  # Optional for playground test results
    timestamp: datetime
    duration_seconds: Optional[float]
    status: EvaluatorResultStatus
    audio_s3_key: Optional[str]
    transcription: Optional[str]
    speaker_segments: Optional[List[Dict[str, Any]]] = None  # [{"speaker": "Speaker 1", "text": "...", "start": 0.0, "end": 5.2}]
    metric_scores: Optional[Dict[str, Any]]
    celery_task_id: Optional[str]
    error_message: Optional[str]
    # Set for simulation trials. None on suite runs that only record a status.
    passed: Optional[bool] = None
    
    # Call tracking fields (for voice AI integrations)
    call_event: Optional[str] = None
    provider_call_id: Optional[str] = None
    provider_platform: Optional[str] = None
    call_data: Optional[Dict[str, Any]] = None  # Full call details from provider
    call_recording_source: Optional[str] = None
    synthetic_call_trace_id: Optional[UUID] = None
    call_trace_status: Optional[str] = None

    created_at: datetime
    updated_at: datetime
    created_by: Optional[str]
    
    # Related entities (optional, populated when requested)
    agent: Optional[AgentResponse] = None
    persona: Optional[PersonaResponse] = None
    scenario: Optional[ScenarioResponse] = None
    evaluator: Optional[EvaluatorResponse] = None

    @field_validator('status', mode='before')
    @classmethod
    def convert_status(cls, v):
        """Convert string to EvaluatorResultStatus (handles uppercase DB values)."""
        if v is None:
            return None
        if isinstance(v, str):
            v_lower = v.lower()
            try:
                return EvaluatorResultStatus(v_lower)
            except ValueError:
                for enum_member in EvaluatorResultStatus:
                    if enum_member.name == v or enum_member.value == v:
                        return enum_member
                raise ValueError(f"Invalid EvaluatorResultStatus value: {v}")
        return v
    
    model_config = ConfigDict(from_attributes=True)


# ============================================
# ALERTING SCHEMAS
# ============================================

class AlertCreate(BaseModel):
    """Schema for creating an alert."""
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    data_source: AlertDataSource = AlertDataSource.EVALUATIONS
    
    # Metric condition
    metric_type: AlertMetricType = AlertMetricType.NUMBER_OF_CALLS
    aggregation: AlertAggregation = AlertAggregation.SUM
    operator: AlertOperator = AlertOperator.GREATER_THAN
    threshold_value: float = Field(..., description="Threshold value for the alert")
    time_window_minutes: int = Field(default=60, ge=1, description="Time window in minutes for aggregation")
    alert_on_missing_data: bool = Field(
        default=False,
        description="Treat no volume data as zero (silence / no-traffic alerts)",
    )

    # Agent selection (null means all agents)
    agent_ids: Optional[List[UUID]] = None
    
    # Notification settings
    notify_frequency: AlertNotifyFrequency = AlertNotifyFrequency.IMMEDIATE
    notify_emails: Optional[List[str]] = Field(default=None, description="List of email addresses to notify")
    notify_webhooks: Optional[List[str]] = Field(default=None, description="List of webhook URLs (Slack, etc.)")
    notify_pagerduty_routing_keys: Optional[List[str]] = Field(
        default=None, description="PagerDuty Events API v2 routing keys"
    )
    
    model_config = ConfigDict(json_schema_extra={
            "example": {
                "name": "High Call Volume Alert",
                "description": "Alert when call volume exceeds threshold",
                "metric_type": "number_of_calls",
                "aggregation": "sum",
                "operator": ">",
                "threshold_value": 100,
                "time_window_minutes": 60,
                "agent_ids": None,
                "notify_frequency": "immediate",
                "notify_emails": ["admin@example.com"],
                "notify_webhooks": ["https://hooks.slack.com/services/xxx"]
            }
        })


class AlertUpdate(BaseModel):
    """Schema for updating an alert."""
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = None
    data_source: Optional[AlertDataSource] = None
    
    # Metric condition
    metric_type: Optional[AlertMetricType] = None
    aggregation: Optional[AlertAggregation] = None
    operator: Optional[AlertOperator] = None
    threshold_value: Optional[float] = None
    time_window_minutes: Optional[int] = Field(default=None, ge=1)
    alert_on_missing_data: Optional[bool] = None

    # Agent selection
    agent_ids: Optional[List[UUID]] = None
    
    # Notification settings
    notify_frequency: Optional[AlertNotifyFrequency] = None
    notify_emails: Optional[List[str]] = None
    notify_webhooks: Optional[List[str]] = None
    notify_pagerduty_routing_keys: Optional[List[str]] = None
    
    # Status
    status: Optional[AlertStatus] = None


class AlertResponse(BaseModel):
    """Schema for alert response."""
    id: UUID
    organization_id: UUID
    name: str
    description: Optional[str]
    data_source: AlertDataSource = AlertDataSource.EVALUATIONS
    
    # Metric condition
    metric_type: AlertMetricType
    aggregation: AlertAggregation
    operator: AlertOperator
    threshold_value: float
    time_window_minutes: int
    alert_on_missing_data: bool = False

    # Agent selection
    agent_ids: Optional[List[UUID]]
    
    # Notification settings
    notify_frequency: AlertNotifyFrequency
    notify_emails: Optional[List[str]]
    notify_webhooks: Optional[List[str]]
    notify_pagerduty_routing_keys: Optional[List[str]] = None
    
    # Status
    status: AlertStatus
    
    # Metadata
    created_at: datetime
    updated_at: datetime
    created_by: Optional[str]

    @field_validator('data_source', mode='before')
    @classmethod
    def convert_data_source(cls, v):
        if v is None:
            return AlertDataSource.EVALUATIONS
        if isinstance(v, str):
            v_lower = v.lower()
            try:
                return AlertDataSource(v_lower)
            except ValueError:
                for enum_member in AlertDataSource:
                    if enum_member.value == v_lower:
                        return enum_member
                raise ValueError(f"Invalid AlertDataSource value: {v}")
        return v

    @field_validator('metric_type', mode='before')
    @classmethod
    def convert_metric_type(cls, v):
        """Convert string to AlertMetricType."""
        if v is None:
            return None
        if isinstance(v, str):
            v_lower = v.lower()
            try:
                return AlertMetricType(v_lower)
            except ValueError:
                for enum_member in AlertMetricType:
                    if enum_member.name == v or enum_member.value == v:
                        return enum_member
                raise ValueError(f"Invalid AlertMetricType value: {v}")
        return v

    @field_validator('aggregation', mode='before')
    @classmethod
    def convert_aggregation(cls, v):
        """Convert string to AlertAggregation."""
        if v is None:
            return None
        if isinstance(v, str):
            v_lower = v.lower()
            try:
                return AlertAggregation(v_lower)
            except ValueError:
                for enum_member in AlertAggregation:
                    if enum_member.name == v or enum_member.value == v:
                        return enum_member
                raise ValueError(f"Invalid AlertAggregation value: {v}")
        return v

    @field_validator('operator', mode='before')
    @classmethod
    def convert_operator(cls, v):
        """Convert string to AlertOperator."""
        if v is None:
            return None
        if isinstance(v, str):
            try:
                return AlertOperator(v)
            except ValueError:
                for enum_member in AlertOperator:
                    if enum_member.name == v or enum_member.value == v:
                        return enum_member
                raise ValueError(f"Invalid AlertOperator value: {v}")
        return v

    @field_validator('notify_frequency', mode='before')
    @classmethod
    def convert_notify_frequency(cls, v):
        """Convert string to AlertNotifyFrequency."""
        if v is None:
            return None
        if isinstance(v, str):
            v_lower = v.lower()
            try:
                return AlertNotifyFrequency(v_lower)
            except ValueError:
                for enum_member in AlertNotifyFrequency:
                    if enum_member.name == v or enum_member.value == v:
                        return enum_member
                raise ValueError(f"Invalid AlertNotifyFrequency value: {v}")
        return v

    @field_validator('status', mode='before')
    @classmethod
    def convert_status(cls, v):
        """Convert string to AlertStatus."""
        if v is None:
            return None
        if isinstance(v, str):
            v_lower = v.lower()
            try:
                return AlertStatus(v_lower)
            except ValueError:
                for enum_member in AlertStatus:
                    if enum_member.name == v or enum_member.value == v:
                        return enum_member
                raise ValueError(f"Invalid AlertStatus value: {v}")
        return v
    
    model_config = ConfigDict(from_attributes=True)


class AlertHistoryResponse(BaseModel):
    """Schema for alert history response."""
    id: UUID
    organization_id: UUID
    alert_id: UUID
    
    # Trigger information
    triggered_at: datetime
    triggered_value: float
    threshold_value: float
    
    # Status
    status: AlertHistoryStatus
    
    # Notification tracking
    notified_at: Optional[datetime]
    notification_details: Optional[Dict[str, Any]]
    
    # Resolution
    acknowledged_at: Optional[datetime]
    acknowledged_by: Optional[str]
    resolved_at: Optional[datetime]
    resolved_by: Optional[str]
    resolution_notes: Optional[str]
    
    # Additional context
    context_data: Optional[Dict[str, Any]]
    
    # Metadata
    created_at: datetime
    updated_at: datetime
    
    # Related alert info (optional)
    alert: Optional[AlertResponse] = None

    @field_validator('status', mode='before')
    @classmethod
    def convert_status(cls, v):
        """Convert string to AlertHistoryStatus."""
        if v is None:
            return None
        if isinstance(v, str):
            v_lower = v.lower()
            try:
                return AlertHistoryStatus(v_lower)
            except ValueError:
                for enum_member in AlertHistoryStatus:
                    if enum_member.name == v or enum_member.value == v:
                        return enum_member
                raise ValueError(f"Invalid AlertHistoryStatus value: {v}")
        return v
    
    model_config = ConfigDict(from_attributes=True)


class AlertHistoryUpdate(BaseModel):
    """Schema for updating alert history (acknowledge/resolve)."""
    status: Optional[AlertHistoryStatus] = None
    acknowledged_by: Optional[str] = None
    resolved_by: Optional[str] = None
    resolution_notes: Optional[str] = None


# ============================================
# CRON JOB SCHEMAS
# ============================================

class CronJobCreate(BaseModel):
    """Schema for creating a cron job."""
    name: str = Field(..., min_length=1, max_length=255)
    cron_expression: str = Field(..., min_length=1, max_length=100, description="Cron expression (e.g., '0 9 * * 1-5')")
    timezone: str = Field(default="UTC", max_length=100, description="Timezone for the cron schedule")
    max_runs: int = Field(
        default=0,
        ge=0,
        le=1000,
        description="Maximum runs (0 = unlimited)",
    )
    interval_days: Optional[int] = Field(
        default=None,
        ge=1,
        le=365,
        description="If set, schedule by fixed day interval instead of cron only",
    )
    evaluator_ids: Optional[List[UUID]] = Field(
        None,
        description="Evaluator IDs to trigger (expanded with evaluator_suite_ids when both are set).",
    )
    evaluator_suite_ids: Optional[List[UUID]] = Field(
        None,
        description="Evaluator suite IDs whose combinations are expanded into evaluator_ids.",
    )
    
    model_config = ConfigDict(json_schema_extra={
            "example": {
                "name": "Daily Evaluation Run",
                "cron_expression": "0 9 * * 1-5",
                "timezone": "America/New_York",
                "max_runs": 100,
                "evaluator_ids": ["123e4567-e89b-12d3-a456-426614174000"]
            }
        })


class CronJobUpdate(BaseModel):
    """Schema for updating a cron job."""
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    cron_expression: Optional[str] = Field(None, min_length=1, max_length=100)
    timezone: Optional[str] = Field(None, max_length=100)
    max_runs: Optional[int] = Field(None, ge=0, le=1000)
    interval_days: Optional[int] = Field(None, ge=1, le=365)
    evaluator_ids: Optional[List[UUID]] = None
    evaluator_suite_ids: Optional[List[UUID]] = None
    status: Optional[CronJobStatus] = None


class CronJobResponse(BaseModel):
    """Schema for cron job response."""
    id: UUID
    organization_id: UUID
    name: str
    job_type: str = "evaluator_run"
    is_system: bool = False
    cron_expression: str
    timezone: str
    interval_days: Optional[int] = None
    max_runs: int
    current_runs: int
    evaluator_ids: List[UUID]
    status: CronJobStatus
    next_run_at: Optional[datetime]
    last_run_at: Optional[datetime]
    last_dispatch_celery_task_id: Optional[str] = None
    last_dispatch_status: Optional[str] = None
    last_dispatch_error: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    created_by: Optional[str]

    @field_validator('status', mode='before')
    @classmethod
    def convert_status(cls, v):
        """Convert string to CronJobStatus."""
        if v is None:
            return None
        if isinstance(v, str):
            v_lower = v.lower()
            try:
                return CronJobStatus(v_lower)
            except ValueError:
                for enum_member in CronJobStatus:
                    if enum_member.value.lower() == v_lower:
                        return enum_member
                raise ValueError(f"Invalid status: {v}")
        return v

    @field_validator('evaluator_ids', mode='before')
    @classmethod
    def convert_evaluator_ids(cls, v):
        """Convert evaluator_ids from JSON to list of UUIDs."""
        if v is None:
            return []
        if isinstance(v, list):
            return [UUID(str(id)) if not isinstance(id, UUID) else id for id in v]
        return v

    model_config = ConfigDict(from_attributes=True)


# ============================================
# PROMPT PARTIAL SCHEMAS
# ============================================

class MetricPartialChild(BaseModel):
    """One categorization label inside a metric partial."""

    name: str = Field(..., min_length=1)
    description: str = ""
    example: str = ""


class MetricPartialContent(BaseModel):
    """Structured JSON payload stored in metric partial ``content``."""

    schema_version: int = 1
    metric_kind: Literal["single", "category"]
    description: str = ""
    children: Optional[List[MetricPartialChild]] = None


class PromptPartialCreate(BaseModel):
    """Schema for creating a prompt partial."""
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    content: str = Field(..., min_length=1)
    tags: Optional[List[str]] = None


class PromptPartialUpdate(BaseModel):
    """Schema for updating a prompt partial."""
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = None
    content: Optional[str] = Field(None, min_length=1)
    tags: Optional[List[str]] = None
    change_summary: Optional[str] = None


class PromptPartialVersionResponse(BaseModel):
    """Schema for prompt partial version response."""
    id: UUID
    prompt_partial_id: UUID
    version: int
    content: str
    change_summary: Optional[str]
    created_at: datetime
    created_by: Optional[str]

    model_config = ConfigDict(from_attributes=True)


class AgentFlowNode(BaseModel):
    """One step in an LLM-inferred agent logic flowchart."""

    id: str
    label: str
    node_type: Literal["start", "decision", "action", "terminal"] = "action"
    position_x: Optional[float] = None
    position_y: Optional[float] = None
    prompt_excerpt: Optional[str] = None
    start_offset: Optional[int] = None
    end_offset: Optional[int] = None


class AgentFlowEdge(BaseModel):
    """Directed transition between two agent flow nodes."""

    source: str
    target: str
    condition: Optional[str] = None


class AgentFlowNodeLayout(BaseModel):
    id: str
    position_x: float
    position_y: float


class AgentFlowLayoutSaveRequest(BaseModel):
    nodes: List[AgentFlowNodeLayout] = Field(default_factory=list)


class AgentFlowGraph(BaseModel):
    """Aggregate flow diagram for an imported production agent prompt."""

    nodes: List[AgentFlowNode] = Field(default_factory=list)
    edges: List[AgentFlowEdge] = Field(default_factory=list)
    generated_at: Optional[datetime] = None
    provider: Optional[str] = None
    model: Optional[str] = None
    layout_saved_at: Optional[datetime] = None
    prompt_content_hash: Optional[str] = None
    mapping_error: Optional[str] = None
    generation_error: Optional[str] = None


class PromptPartialResponse(BaseModel):
    """Schema for prompt partial response."""
    id: UUID
    organization_id: UUID
    name: str
    description: Optional[str]
    content: str
    tags: Optional[List[str]]
    current_version: int
    agent_flowchart: Optional[AgentFlowGraph] = None
    agent_flowchart_status: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    created_by: Optional[str]

    model_config = ConfigDict(from_attributes=True)


class PromptPushResponse(BaseModel):
    """One live provider prompt push. The prompt text lives on the version row."""

    id: UUID
    prompt_partial_id: UUID
    prompt_version: int
    provider: str
    external_agent_id: str
    external_agent_name: Optional[str] = None
    integration_id: Optional[UUID] = None
    evaluation_id: Optional[UUID] = None
    pushed_by: Optional[str] = None
    status: str
    error_message: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PromptPartialDetailResponse(PromptPartialResponse):
    """Schema for prompt partial detail with versions."""
    versions: List[PromptPartialVersionResponse] = []
    pushes: List[PromptPushResponse] = []

    model_config = ConfigDict(from_attributes=True)


# ============================================
# TELEPHONY SCHEMAS (provider-agnostic)
# ============================================


class TelephonyIntegrationCreate(BaseModel):
    """Schema for creating a telephony provider integration."""

    provider: str = "plivo"
    name: Optional[str] = None
    auth_id: str
    auth_token: str
    verify_app_uuid: Optional[str] = None
    voice_app_id: Optional[str] = None
    sip_domain: Optional[str] = None
    masking_config: Optional[Dict[str, Any]] = None
    is_default: Optional[bool] = Field(
        None,
        description=(
            "Mark this credential as the default for the (org, provider). "
            "If omitted and no default exists yet, this row becomes the default."
        ),
    )


class TelephonyIntegrationUpdate(BaseModel):
    """Schema for partial updates to a telephony provider integration."""

    id: Optional[UUID] = None
    provider: Optional[str] = None
    name: Optional[str] = None
    auth_id: Optional[str] = None
    auth_token: Optional[str] = None
    verify_app_uuid: Optional[str] = None
    voice_app_id: Optional[str] = None
    sip_domain: Optional[str] = None
    masking_config: Optional[Dict[str, Any]] = None
    is_active: Optional[bool] = None


class TelephonyIntegrationResponse(BaseModel):
    """Safe response model for telephony integration without secrets."""

    id: UUID
    organization_id: UUID
    provider: str
    name: Optional[str] = None
    verify_app_uuid: Optional[str]
    voice_app_id: Optional[str]
    sip_domain: Optional[str]
    masking_config: Optional[Dict[str, Any]]
    is_active: bool
    is_default: bool = False
    last_tested_at: Optional[datetime]
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class TelephonyPhoneNumberResponse(BaseModel):
    """Telephony phone number inventory response schema."""

    id: UUID
    phone_number: str
    country_iso2: Optional[str]
    region: Optional[str]
    number_type: Optional[str]
    capabilities: Optional[Dict[str, Any]]
    is_masking_pool: bool
    inbound_enabled: Optional[bool] = None
    outbound_enabled: Optional[bool] = None
    source: Optional[str] = None
    agent_id: Optional[UUID]
    linked_agent_name: Optional[str] = None
    provider: Optional[str] = None
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


class TelephonyDialTargetCreate(BaseModel):
    """Schema for creating a saved outbound dial target."""
    phone_number: str
    label: Optional[str] = None


class TelephonyDialTargetUpdate(BaseModel):
    """Schema for updating a saved outbound dial target."""
    phone_number: Optional[str] = None
    label: Optional[str] = None


class TelephonyDialTargetResponse(BaseModel):
    """Schema for dial target response."""
    id: UUID
    phone_number: str
    label: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class TelephonyVerifyStartRequest(BaseModel):
    """Request schema for starting voice OTP verification."""

    phone_number: str
    provider: str = "plivo"


class TelephonyVerifyStartResponse(BaseModel):
    """Response schema for started voice OTP verification."""

    session_id: UUID
    provider_session_uuid: str
    status: str
    message: str


class TelephonyVerifyCheckRequest(BaseModel):
    """Request schema for checking a submitted OTP code."""

    session_id: UUID
    otp_code: str
    provider: str = "plivo"


class TelephonyVerifyCheckResponse(BaseModel):
    """Response schema for OTP check status."""

    verified: bool
    status: str
    message: str


class TelephonyMaskingSessionCreate(BaseModel):
    """Request schema for creating a number masking session."""

    party_a_number: str
    party_b_number: str
    provider: str = "plivo"
    expires_in_minutes: Optional[int] = 60
    metadata: Optional[Dict[str, Any]] = None
    provider: str = "plivo"


class TelephonyMaskingSessionResponse(BaseModel):
    """Response schema for masking sessions."""

    id: UUID
    masked_number: str
    party_a_number: str
    party_b_number: str
    status: str
    expires_at: Optional[datetime]
    created_at: datetime

    class Config:
        from_attributes = True


class TelephonyOutboundCallRequest(BaseModel):
    """Request schema for outbound call initiation."""

    from_number: str
    to_number: str
    answer_url: Optional[str] = None
    agent_id: Optional[UUID] = None


class TelephonyOutboundCallResponse(BaseModel):
    """Response schema for outbound call initiation."""

    provider_request_uuid: str
    call_status: str
    from_number: str
    to_number: str
    message: str


# --- Call Import Schemas ---

class CallImportRowResponse(BaseModel):
    """Single row within a call-import batch."""

    id: UUID
    row_index: int
    # Renamed from ``external_call_id`` (DB column renamed in migration
    # ``034_call_import_schemas``). Same data, same uniqueness rules.
    conversation_id: str
    recording_url: Optional[str] = None
    recording_date: Optional[date] = None
    # Production transcript: the value supplied via the CSV upload.
    transcript: Optional[str] = None
    transcript_source: Optional[str] = None
    transcript_provider: Optional[str] = None
    transcript_model: Optional[str] = None
    transcript_status: Optional[str] = None
    transcript_error: Optional[str] = None
    transcribed_at: Optional[datetime] = None
    # Diarised transcript: produced by the post-hoc diarisation
    # worker. Independent of ``transcript`` so manual diarisation
    # never overwrites the CSV-supplied production value.
    diarised_transcript: Optional[str] = None
    diarised_transcript_provider: Optional[str] = None
    diarised_transcript_model: Optional[str] = None
    diarised_transcript_status: Optional[str] = None
    diarised_transcript_error: Optional[str] = None
    diarised_at: Optional[datetime] = None
    # LLM that turned the STT plain-text output into structured
    # ``diarised_segments``. Surfaced in the row detail panel so
    # reviewers can see "Diarised by openai/gpt-4o-mini" next to
    # the swap toggle. NULL on rows diarised by the legacy pyannote
    # worker (which has been removed).
    diarised_llm_provider: Optional[str] = None
    diarised_llm_model: Optional[str] = None
    # The exact prompt the LLM diariser ran with. Persisted so a
    # reviewer can copy it back into the modal and reproduce the
    # turn layout against a different STT pass.
    diarised_prompt: Optional[str] = None
    # Structured speaker turns produced by the diarisation worker. Each
    # entry is `{ "speaker": "agent"|"user"|"speaker_N", "text": str,
    # "start": float, "end": float, "raw_speaker": "Speaker 1" }`. The
    # plain ``diarised_transcript`` field above is a `<speaker>: <text>`
    # rendering of this list with ``diarised_speaker_swap`` applied.
    diarised_segments: Optional[List[Dict[str, Any]]] = None
    # When True the agent <-> user mapping in ``diarised_segments`` is
    # inverted at render / export time. The worker writes the canonical
    # mapping using the "first speaker is the agent" heuristic; the swap
    # toggle lets reviewers correct that without re-running diarisation.
    diarised_speaker_swap: bool = False
    status: CallImportRowStatus
    recording_s3_key: Optional[str] = None
    recording_content_type: Optional[str] = None
    recording_size_bytes: Optional[int] = None
    error_message: Optional[str] = None
    attempts: int
    raw_columns: Optional[Dict[str, Any]] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


# --- Call Import Schema (Input Parameter definitions) ---


class CallImportSchemaParameterBase(BaseModel):
    """A single typed parameter inside a Call Import schema.

    Used both in request bodies (create / update) and as the building
    block of :class:`CallImportSchemaParameterResponse`. Names are
    case-insensitive unique within their parent schema.
    """

    name: str = Field(
        ...,
        min_length=1,
        max_length=255,
        description=(
            "Parameter name as it appears in the schema editor and the "
            "upload mapping table. Must be unique within the schema "
            "(case-insensitive)."
        ),
    )
    type: CallImportParameterType = Field(
        ...,
        description=(
            "Parameter type. One of conversation_id / recording_url / "
            "recording_date / transcript / text / number / boolean / "
            "datetime / url. Exactly one parameter of type "
            "'conversation_id' must be present; at most one each of "
            "'recording_url', 'recording_date', and 'transcript'. "
            "Only conversation_id is forced required."
        ),
    )
    description: Optional[str] = Field(
        default=None,
        max_length=2048,
        description="Free-text help shown next to the parameter in the mapping UI.",
    )
    is_required: bool = Field(
        default=False,
        description=(
            "When True, the parameter must be mapped to a CSV column on "
            "every upload. The ``conversation_id`` parameter is always "
            "required and is force-set to True by the server."
        ),
    )


class CallImportSchemaParameterCreate(CallImportSchemaParameterBase):
    """Create payload for a single parameter (inside a schema CRUD body)."""


class CallImportSchemaParameterResponse(CallImportSchemaParameterBase):
    """Response shape including the persisted id + ordering."""

    id: UUID
    ordering: int

    model_config = ConfigDict(from_attributes=True)


def _validate_schema_parameters(
    parameters: List[CallImportSchemaParameterBase],
) -> List[CallImportSchemaParameterBase]:
    """Apply the cross-parameter invariants shared by create + update."""

    if not parameters:
        raise ValueError("Schema must define at least one parameter.")

    seen_names: set[str] = set()
    conv_count = 0
    recording_date_count = 0
    rec_url_count = 0
    transcript_count = 0
    for param in parameters:
        norm = param.name.strip().lower()
        if not norm:
            raise ValueError("Parameter name must be non-empty.")
        if norm in seen_names:
            raise ValueError(
                f"Duplicate parameter name '{param.name}' "
                "(names must be unique within a schema)."
            )
        seen_names.add(norm)
        if param.type == CallImportParameterType.CONVERSATION_ID:
            conv_count += 1
        elif param.type == CallImportParameterType.RECORDING_DATE:
            recording_date_count += 1
        elif param.type == CallImportParameterType.RECORDING_URL:
            rec_url_count += 1
        elif param.type == CallImportParameterType.TRANSCRIPT:
            transcript_count += 1

    if conv_count != 1:
        raise ValueError(
            "Schema must contain exactly one parameter of type "
            "'conversation_id'."
        )
    if rec_url_count > 1:
        raise ValueError(
            "Schema may contain at most one parameter of type "
            "'recording_url'."
        )
    if recording_date_count > 1:
        raise ValueError(
            "Schema may contain at most one parameter of type "
            "'recording_date'."
        )
    if transcript_count > 1:
        raise ValueError(
            "Schema may contain at most one parameter of type 'transcript'."
        )
    return parameters


class CallImportSchemaCreate(BaseModel):
    """Create body for a new call-import schema."""

    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = Field(default=None, max_length=2048)
    parameters: List[CallImportSchemaParameterCreate] = Field(
        ...,
        description=(
            "Ordered list of parameters. Order is preserved; the server "
            "stamps ``ordering`` from the list index."
        ),
    )

    @model_validator(mode="after")
    def _check_parameters(self):
        _validate_schema_parameters(list(self.parameters))
        return self


class CallImportSchemaUpdate(BaseModel):
    """Patch body for an existing schema (full parameter replacement)."""

    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    description: Optional[str] = Field(default=None, max_length=2048)
    parameters: Optional[List[CallImportSchemaParameterCreate]] = Field(
        default=None,
        description=(
            "If provided, REPLACES the full set of parameters on the "
            "schema. Omit to leave parameters untouched."
        ),
    )

    @model_validator(mode="after")
    def _check_parameters(self):
        if self.parameters is not None:
            _validate_schema_parameters(list(self.parameters))
        return self


class CallImportSchemaResponse(BaseModel):
    """Read response for a single schema."""

    id: UUID
    organization_id: UUID
    workspace_id: UUID
    name: str
    description: Optional[str] = None
    parameters: List[CallImportSchemaParameterResponse] = Field(default_factory=list)
    # How many CallImport batches reference this schema. Populated by the
    # router when listing; defaults to 0 on detail responses where the
    # caller doesn't need it.
    usage_count: int = 0
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CallImportSchemaListResponse(BaseModel):
    """Paginated list of schemas."""

    items: List[CallImportSchemaResponse] = Field(default_factory=list)
    total: int


class CallImportTagResponse(BaseModel):
    """Tag attached to call import batches."""

    id: UUID
    name: str
    color: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CallImportTagCreate(BaseModel):
    """Create a new call-import tag for the organization."""

    name: str = Field(..., min_length=1, max_length=255)
    color: Optional[str] = Field(None, max_length=32)


class CallImportTagUpdate(BaseModel):
    """Partial update for a call-import tag."""

    name: Optional[str] = Field(None, min_length=1, max_length=255)
    color: Optional[str] = Field(None, max_length=32)


class CallImportPreviewSheet(BaseModel):
    """One worksheet (or one CSV file synthesized as a single sheet)."""

    name: str = Field(..., description="Sheet name for xlsx; filename for csv.")
    headers: List[str] = Field(
        default_factory=list,
        description="Column headers from the first non-empty row.",
    )
    row_count: int = Field(
        ...,
        description="Approximate count of data rows (excluding the header row).",
    )


class CallImportSourceRowSkip(BaseModel):
    """One source spreadsheet row skipped during parse (identity / recording URL)."""

    source_row: int = Field(
        ...,
        description="1-based row index in the source file (same semantics as parse errors).",
    )
    reason: str = Field(
        ...,
        description=(
            "Machine-readable skip reason, e.g. missing_conversation_id, "
            "missing_recording_url, missing_transcript, missing_required_parameter, "
            "invalid_recording_url."
        ),
    )
    message: str = Field(
        ...,
        description="Human-readable explanation shown in the UI.",
    )


class PlatformImportAgentRef(BaseModel):
    """Provider agent this platform import was scoped to."""

    id: str
    name: str
    medium: Optional[str] = None


class CallImportResponse(BaseModel):
    """Summary of a call-import batch."""

    id: UUID
    organization_id: UUID
    workspace_id: UUID
    # Provider is optional in the new staged flow (only resolved at the
    # IMPORT stage). Stays populated for all post-import batches.
    provider: Optional[str] = None
    telephony_integration_id: Optional[UUID] = None
    original_filename: Optional[str] = None
    sheet_name: Optional[str] = None
    dataset: Optional[str] = None
    content_modality: Optional[str] = Field(
        None,
        description="voice (default) or chat for transcript-only import batches.",
    )
    tags: List[CallImportTagResponse] = Field(default_factory=list)
    # New schema-driven mapping. Empty on legacy batches; pre-schema
    # batches keep their values in ``column_mapping`` / ``extra_columns``
    # / ``custom_column_mapping`` below for backwards-compatibility.
    schema_id: Optional[UUID] = None
    parameter_mapping: Dict[str, str] = Field(default_factory=dict)
    column_mapping: Dict[str, Optional[str]] = Field(default_factory=dict)
    extra_columns: List[str] = Field(default_factory=list)
    custom_column_mapping: Dict[str, str] = Field(default_factory=dict)
    # Persisted "drop these columns" decision captured at MAP time.
    # Empty for legacy one-shot uploads where the value was ephemeral.
    skipped_columns: List[str] = Field(default_factory=list)
    source_row_skips: List[CallImportSourceRowSkip] = Field(
        default_factory=list,
        description=(
            "Source rows skipped at parse time because of missing/invalid "
            "conversation ID or recording URL."
        ),
    )
    # Source-file staging fields populated at UPLOAD time. ``None`` on
    # legacy batches imported via the one-shot ``POST /upload`` endpoint.
    source_s3_key: Optional[str] = None
    source_format: Optional[str] = None
    source_size_bytes: Optional[int] = None
    source_content_type: Optional[str] = None
    # Snapshot of the file's sheets + headers captured at UPLOAD time
    # so the MAP UI can render without re-fetching the file from S3.
    available_sheets: Optional[List[CallImportPreviewSheet]] = None
    total_rows: int
    completed_rows: int
    failed_rows: int
    import_rows_processing: int = Field(
        0,
        description=(
            "Import rows currently in the processing status. Used to keep "
            "recording-download progress polling after an evaluation exists."
        ),
    )
    status: CallImportStatus
    error_message: Optional[str] = None
    latest_evaluation_status: Optional[str] = Field(
        None,
        description=(
            "Status of the most recent evaluation run for this batch, "
            "when any evaluation exists."
        ),
    )
    latest_evaluation_transcript_source: Optional[str] = Field(
        None,
        description=(
            "transcript_source of the most recent evaluation run, when any "
            "evaluation exists."
        ),
    )
    latest_evaluation_total_rows: Optional[int] = Field(
        None,
        description="total_rows of the most recent evaluation run.",
    )
    latest_evaluation_completed_rows: Optional[int] = Field(
        None,
        description=(
            "completed_rows of the most recent evaluation run, including "
            "unflushed Redis deltas."
        ),
    )
    latest_evaluation_failed_rows: Optional[int] = Field(
        None,
        description=(
            "failed_rows of the most recent evaluation run, including "
            "unflushed Redis deltas."
        ),
    )
    latest_evaluation_bulk_operation: Optional[str] = Field(
        None,
        description="In-flight bulk op on the latest evaluation (retry, abort, etc.).",
    )
    latest_evaluation_inference_mode: Optional[Literal["sync", "batch"]] = Field(
        None,
        description="inference_mode of the most recent evaluation run.",
    )
    latest_evaluation_batch_phase: Optional[
        Literal["preparing", "submitting", "at_provider", "writing_scores"]
    ] = Field(
        None,
        description=(
            "Batch phase of the latest evaluation, from its active provider "
            "jobs. Null unless the run is batch mode and pending/running."
        ),
    )
    any_evaluation_poll_active: bool = Field(
        False,
        description=(
            "True when any evaluation on this import still has in-flight rows, "
            "a bulk operation, or pending/running status (not only the latest run)."
        ),
    )
    created_at: datetime
    updated_at: datetime
    created_by_email: Optional[str] = None
    last_updated_by_email: Optional[str] = None
    voice_integration_id: Optional[UUID] = None
    platform_agents: List[PlatformImportAgentRef] = Field(default_factory=list)
    window_start: Optional[datetime] = None
    window_end: Optional[datetime] = None
    discovery_status: Optional[str] = None
    paused_at: Optional[datetime] = None
    pause_reason: Optional[str] = None
    skip_counts: Dict[str, int] = Field(default_factory=dict)
    imported_agent_partial_id: Optional[UUID] = Field(
        None,
        description="Imported-agent PromptPartial auto-linked from this platform import.",
    )

    model_config = ConfigDict(from_attributes=True)


class CallImportDetailResponse(CallImportResponse):
    """A call-import batch with its rows expanded.

    ``filtered_total_rows`` is only set when the caller passed a ``q``
    search term G�� it lets the UI paginate against the filtered subset
    while still showing the unfiltered ``total_rows`` in the header.

    The ``diarised_*_rows`` counters aggregate
    ``CallImportRow.diarised_transcript_status`` across the batch so the
    UI can render a transcribe-and-diarise progress bar without paging
    through every row. Rows that have never been touched by the
    transcribe/diarise worker (``status='idle'``) are NOT counted here G��
    callers compute the idle bucket as
    ``total_rows - (pending + running + completed + failed)``.
    """

    rows: List[CallImportRowResponse] = Field(default_factory=list)
    filtered_total_rows: Optional[int] = None
    diarised_pending_rows: int = 0
    diarised_running_rows: int = 0
    diarised_completed_rows: int = 0
    diarised_failed_rows: int = 0
    platform_progress: Optional[Dict[str, Any]] = None


class CallImportListResponse(BaseModel):
    """Paginated list of call-import batches."""

    items: List[CallImportResponse]
    total: int
    page: int
    page_size: int


class CallImportDispatchLimitSnapshot(BaseModel):
    """Configured and live Redis in-flight caps for eval work."""

    global_limit: int
    global_inflight: int
    global_at_capacity: bool
    org_limit: int
    org_inflight: int
    org_at_capacity: bool
    workspace_limit: int
    job_limit: int
    fair_dispatch_batch_size: int


class CallImportDispatchFairDispatchSnapshot(BaseModel):
    """Fair-dispatch scheduler metadata from Redis."""

    global_rr_cursor: int
    dispatch_dedupe_active: bool
    dispatch_queue: str
    at_capacity_backoff_seconds: int


class CallImportDispatchEvaluationSnapshot(BaseModel):
    """One in-flight evaluation run with row counters."""

    evaluation_id: UUID
    call_import_id: UUID
    status: str
    total_rows: int
    pending_rows: int
    running_rows: int
    job_inflight: int
    job_at_capacity: bool


class CallImportDispatchWorkspaceSnapshot(BaseModel):
    """Per-workspace pending dispatch + slot usage."""

    workspace_id: UUID
    workspace_name: Optional[str] = None
    workspace_slug: Optional[str] = None
    inflight: int
    inflight_at_capacity: bool
    pending_dispatch_rows: int
    pending_import_rows: int
    eval_rr_cursor: int
    active_evaluations: int
    evaluations: List[CallImportDispatchEvaluationSnapshot] = Field(
        default_factory=list
    )


class CallImportDispatchDiagnosticsResponse(BaseModel):
    """Live operator snapshot for call-import eval fair dispatch."""

    limits: CallImportDispatchLimitSnapshot
    fair_dispatch: CallImportDispatchFairDispatchSnapshot
    workspaces: List[CallImportDispatchWorkspaceSnapshot]
    generated_at: datetime


class CallImportManualAudioFilePresignItem(BaseModel):
    filename: str = Field(..., max_length=512)
    size_bytes: int = Field(..., ge=1)
    content_type: Optional[str] = Field(default=None, max_length=200)


class CallImportManualAudioPresignRequest(BaseModel):
    files: List[CallImportManualAudioFilePresignItem] = Field(..., min_length=1)
    dataset: Optional[str] = Field(
        default=None,
        description="Required when creating a new manual-audio batch.",
    )
    tag_ids: Optional[List[UUID]] = None
    batch_name: Optional[str] = Field(default=None, max_length=255)


class CallImportManualAudioPresignUploadItem(BaseModel):
    row_id: UUID
    recording_s3_key: str
    conversation_id: str
    upload_url: str
    content_type: str
    filename: str


class CallImportManualAudioPresignResponse(BaseModel):
    call_import_id: UUID
    uploads: List[CallImportManualAudioPresignUploadItem]
    total_rows: int
    status: CallImportStatus
    dataset: Optional[str] = None
    tags: List[CallImportTagResponse] = Field(default_factory=list)
    message: str


class CallImportManualAudioCompleteRequest(BaseModel):
    row_ids: List[UUID] = Field(..., min_length=1)


class CallImportManualAudioCompleteResponse(BaseModel):
    verified: int
    call_import_id: UUID
    total_rows: int


class CallImportSourceStagePresignRequest(BaseModel):
    filename: str = Field(..., max_length=512)
    size_bytes: int = Field(..., ge=1)
    content_type: Optional[str] = Field(default=None, max_length=200)
    dataset: str = Field(..., min_length=1)
    tag_ids: Optional[List[UUID]] = None
    schema_id: Optional[UUID] = None
    content_modality: Optional[str] = Field(
        default=None,
        description="Optional 'chat' for transcript-only imports.",
    )


class CallImportSourceStagePresignResponse(BaseModel):
    call_import_id: UUID
    source_s3_key: str
    source_format: str
    upload_url: str
    content_type: str


class CallImportSourceStageCompleteRequest(BaseModel):
    call_import_id: UUID
    filename: str = Field(..., max_length=512)
    size_bytes: int = Field(..., ge=1)
    dataset: str = Field(..., min_length=1)
    tag_ids: Optional[List[UUID]] = None
    schema_id: Optional[UUID] = None
    content_modality: Optional[str] = None


class CallImportUploadResponse(BaseModel):
    """Response returned right after a CSV is accepted."""

    id: UUID
    total_rows: int
    status: CallImportStatus
    dataset: Optional[str] = None
    tags: List[CallImportTagResponse] = Field(default_factory=list)
    message: str


class CallImportDeleteResponse(BaseModel):
    """Response after a whole-batch call-import delete is accepted."""

    id: UUID
    status: Literal["accepted", "completed"] = Field(
        ...,
        description=(
            "``accepted`` when teardown was queued to run asynchronously; "
            "``completed`` when the batch was already removed."
        ),
    )


class CallImportPreviewResponse(BaseModel):
    """Sheets/headers extracted from an uploaded CSV or Excel workbook.

    The frontend uses this to drive the column-mapping UI without doing
    its own parsing G�� keeps client and server in lockstep on quoted
    fields, encodings, and Excel cell coercion.
    """

    format: str = Field(..., description="One of 'csv' or 'xlsx'.")
    sheets: List[CallImportPreviewSheet] = Field(default_factory=list)


class CallImportUpdate(BaseModel):
    """Partial update of a call-import batch."""

    original_filename: Optional[str] = Field(
        None,
        description=(
            "User-facing batch label shown in the UI. Pass an empty string to clear."
        ),
    )
    dataset: Optional[str] = Field(
        None,
        description=(
            "Free-text dataset label. Pass an empty string to clear the dataset."
        ),
    )
    tag_ids: Optional[List[UUID]] = Field(
        None,
        description=(
            "Replace the full set of tag assignments. Pass an empty list to clear all tags."
        ),
    )
    schema_id: Optional[UUID] = Field(
        None,
        description=(
            "Reassign the Input Parameter schema. Only honoured while the "
            "batch is in ``uploaded`` or ``mapped`` state; once the batch "
            "has rows it's locked to its original schema."
        ),
    )


class CallImportMappingUpdate(BaseModel):
    """Mapping payload for the MAP stage (``PATCH /call-imports/{id}/mapping``).

    Idempotent: callers can submit this multiple times against an
    ``uploaded`` or ``mapped`` batch. Validation re-runs against the
    persisted ``available_sheets`` snapshot every time so the user can
    correct mistakes without re-uploading the file.
    """

    schema_id: UUID = Field(
        ...,
        description=(
            "Reusable Input Parameter schema this batch is mapped against. "
            "Must belong to the active workspace."
        ),
    )
    sheet_name: Optional[str] = Field(
        None,
        description=(
            "Worksheet to use when the staged source file is an Excel "
            "workbook. REQUIRED for xlsx; ignored / rejected for CSV."
        ),
    )
    parameter_mapping: Dict[str, str] = Field(
        default_factory=dict,
        description=(
            "``{schema_parameter_name: source_header}`` map covering every "
            "required schema parameter."
        ),
    )
    skipped_columns: List[str] = Field(
        default_factory=list,
        description=(
            "Source headers the uploader has explicitly skipped. Every "
            "source header must be either mapped or appear here."
        ),
    )


class CallImportStartRequest(BaseModel):
    """Provider + credential picker for the IMPORT stage."""

    provider: Optional[str] = Field(
        default=None,
        description=(
            "Telephony provider key. Must match the "
            "``telephony_integration_id``'s provider. Omit together with "
            "``telephony_integration_id`` to download recordings directly "
            "from CSV-supplied URLs without credentials."
        ),
    )
    telephony_integration_id: Optional[UUID] = Field(
        default=None,
        description=(
            "Specific TelephonyIntegration credential row to use when "
            "downloading recordings for this batch. Omit together with "
            "``provider`` for direct-URL import."
        ),
    )

    @model_validator(mode="after")
    def validate_credential_mode(self) -> "CallImportStartRequest":
        has_provider = bool((self.provider or "").strip())
        has_integration = self.telephony_integration_id is not None
        if has_provider != has_integration:
            raise ValueError(
                "provider and telephony_integration_id must both be provided "
                "or both omitted for direct-URL import."
            )
        return self


# --- Call Import Evaluation Schemas ---


class CallImportEvaluationLLMOverride(BaseModel):
    """Per-metric LLM override used on top of the run-level default.

    Any field left ``None`` falls back to the run-level value (which
    itself falls back to the historical OpenAI/gpt-4o default). This
    lets users pick a specific provider/model for a single metric (e.g.
    a stronger Anthropic model for a tricky qualitative metric) without
    re-typing the rest of the metrics in the run.
    """

    provider: Optional[str] = Field(
        default=None,
        max_length=50,
        description="Override LLM provider key, e.g. 'openai' or 'anthropic'.",
    )
    model: Optional[str] = Field(
        default=None,
        max_length=100,
        description="Override LLM model name, e.g. 'gpt-4o' or 'claude-3-opus'.",
    )
    credential_id: Optional[UUID] = Field(
        default=None,
        description="Optional AIProvider id when the org has multiple credentials.",
    )
    llm_config: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Optional per-metric generation parameters (temperature, top_p, etc.).",
    )


CallImportEvaluationTranscriptSource = Literal["production", "diarised"]


class CallImportEvaluationCreate(BaseModel):
    """Request body for triggering an evaluation over a call-import batch."""

    metric_ids: List[UUID] = Field(
        ...,
        min_length=1,
        description="Org Metric ids to score every completed row against.",
    )
    name: Optional[str] = Field(
        default=None,
        max_length=255,
        description=(
            "Optional human-readable label for the run. Shown in the UI "
            "instead of the UUID prefix."
        ),
    )
    transcript_sources: List[CallImportEvaluationTranscriptSource] = Field(
        default_factory=lambda: ["diarised"],
        min_length=1,
        max_length=1,
        description=(
            "Which transcript to score against. ``'diarised'`` (default) "
            "auto-diarises rows missing a diarised transcript then scores "
            "``diarised_transcript``. ``'production'`` scores the CSV "
            "``transcript`` column directly and skips diarisation."
        ),
    )

    @field_validator("transcript_sources")
    @classmethod
    def _validate_transcript_sources(
        cls, value: List[str]
    ) -> List["CallImportEvaluationTranscriptSource"]:
        allowed = {"production", "diarised"}
        invalid = [src for src in value if src not in allowed]
        if invalid:
            raise ValueError(
                "transcript_sources must be ['production'] or ['diarised'] "
                "(received: "
                + ", ".join(repr(src) for src in invalid)
                + ")."
            )
        return value  # type: ignore[return-value]
    # --- Run-level LLM config ---
    llm_provider: Optional[str] = Field(
        default=None,
        max_length=50,
        description=(
            "Run-level LLM provider key (e.g. 'openai', 'anthropic'). NULL "
            "preserves the historical OpenAI/gpt-4o default."
        ),
    )
    llm_model: Optional[str] = Field(
        default=None,
        max_length=100,
        description="Run-level LLM model name. Required when llm_provider is set.",
    )
    llm_credential_id: Optional[UUID] = Field(
        default=None,
        description="Optional AIProvider row to pin for the run-level LLM.",
    )
    llm_config: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Run-level LLM generation parameters (temperature, top_p, etc.).",
    )
    metric_llm_overrides: Optional[
        Dict[str, CallImportEvaluationLLMOverride]
    ] = Field(
        default=None,
        description=(
            "Optional per-metric LLM overrides keyed by metric UUID. Each "
            "entry overrides the run-level default for that metric only."
        ),
    )
    # --- Auto-transcribe / diarization hook ---
    # Every diarised run auto-diarises rows that don't already have a
    # diarised transcript. The flag stays on the schema so legacy API
    # callers don't 400 immediately, but the route now requires
    # ``stt_provider`` + ``stt_model`` on every run regardless of this
    # value.
    auto_transcribe: bool = Field(
        default=True,
        description=(
            "Auto-diarise rows missing a diarised transcript before "
            "evaluation. Defaults to true and is effectively required: "
            "``stt_provider`` + ``stt_model`` are mandatory on every "
            "evaluation run."
        ),
    )
    transcribe_overwrite: bool = Field(
        default=False,
        description=(
            "When auto_transcribe is on, overwrite existing transcripts "
            "instead of skipping rows that already have one."
        ),
    )
    transcribe_mode: Literal["stt_llm", "llm_only"] = Field(
        default="stt_llm",
        description=(
            "Diarisation pipeline shape for the auto-transcribe step. "
            "'stt_llm' (default) runs STT then an LLM diariser over the "
            "resulting text G�� ``stt_provider`` + ``stt_model`` must be "
            "provided. 'llm_only' skips STT and feeds the audio "
            "directly to the multimodal ``diarization_llm_*`` model "
            "along with ``diarization_prompt``; STT fields must be "
            "omitted in that case."
        ),
    )
    stt_provider: Optional[str] = Field(
        default=None,
        max_length=50,
        description=(
            "STT provider key, e.g. 'deepgram', 'openai'. Required when "
            "``transcribe_mode='stt_llm'`` (the default); must be omitted "
            "when ``transcribe_mode='llm_only'``."
        ),
    )
    stt_model: Optional[str] = Field(
        default=None,
        max_length=100,
        description=(
            "STT model name, e.g. 'nova-2', 'whisper-1'. Same presence "
            "rules as ``stt_provider``."
        ),
    )
    stt_credential_id: Optional[UUID] = Field(
        default=None,
        description="Optional AIProvider/Integration row to pin for STT.",
    )
    stt_language: Optional[str] = Field(
        default=None,
        max_length=20,
        description="ISO language hint for the STT provider, e.g. 'en'.",
    )
    # --- LLM diariser config (mirror of CallImportTranscribeRequest) ---
    # Auto-diarised eval rows go through the same LLM-based diariser as
    # the standalone Transcribe modal G�� the run remembers the provider /
    # model / prompt so a follow-up retry can reproduce them without
    # having to re-prompt the user.
    diarization_llm_provider: Optional[str] = Field(
        default=None,
        max_length=50,
        description=(
            "LLM provider for diarising STT output into agent/user "
            "turns. Required when ``auto_transcribe`` is set (the worker "
            "no longer falls back to pyannote)."
        ),
    )
    diarization_llm_model: Optional[str] = Field(
        default=None,
        max_length=100,
        description="LLM model for the diariser.",
    )
    diarization_llm_credential_id: Optional[UUID] = Field(
        default=None,
        description="Optional AIProvider row to pin for the diariser LLM.",
    )
    diarization_prompt: Optional[str] = Field(
        default=None,
        max_length=10_000,
        description=(
            "Custom system prompt for the diariser LLM; falls back to "
            "the canonical default when blank."
        ),
    )
    discover_new_metrics: bool = Field(
        default=False,
        description=(
            "When true, the LLM is invited to propose net-new top-level "
            "metrics (boolean / rating / category) observed in the "
            "transcripts in addition to scoring the selected metrics. "
            "Candidates surface in the Discovered metrics panel on the "
            "evaluation detail Flow tab and can be promoted into real "
            "standalone Metric rows. Defaults to false so existing "
            "callers retain previous behaviour."
        ),
    )
    inference_mode: Literal["sync", "batch"] = Field(
        default="sync",
        description=(
            "``sync`` (default) scores each row with a live LLM call. "
            "``batch`` submits OpenAI, Anthropic, or Gemini Batch APIs "
            "after transcription. About half the token price; results "
            "can take up to 24 hours. Rejected when any judge model is "
            "not one of those providers, or is a JEV/TEV classifier."
        ),
    )
    # Telephony credentials for unified pipeline (required when batch is mapped).
    provider: Optional[str] = Field(
        default=None,
        description=(
            "Telephony provider key. Required together with "
            "``telephony_integration_id`` when starting evaluation "
            "from a mapped batch. Omit both for direct-URL import."
        ),
    )
    telephony_integration_id: Optional[UUID] = Field(
        default=None,
        description=(
            "TelephonyIntegration credential for recording fetch. "
            "Required together with ``provider`` for credentialed import."
        ),
    )

    @model_validator(mode="after")
    def validate_telephony_credential_mode(self) -> "CallImportEvaluationCreate":
        has_provider = bool((self.provider or "").strip())
        has_integration = self.telephony_integration_id is not None
        if has_provider != has_integration:
            raise ValueError(
                "provider and telephony_integration_id must both be provided "
                "or both omitted for direct-URL evaluation."
            )
        return self


class CallImportEvaluationUpdate(BaseModel):
    """Patch body for editing a previously-created evaluation run."""

    name: Optional[str] = Field(
        default=None,
        max_length=255,
        description="New name for the evaluation. Empty string clears it.",
    )


class CallImportEvaluationBulkDelete(BaseModel):
    """Request body for deleting multiple evaluation runs in one call."""

    evaluation_ids: List[UUID] = Field(
        ...,
        min_length=1,
        description="Evaluation ids to delete.",
    )


class CallImportEvaluationRowRetryFilter(BaseModel):
    """Retry matching evaluation rows in keyset pages instead of by id list."""

    q: Optional[str] = Field(
        default=None,
        max_length=500,
        description="Search conversation_id on the linked import row.",
    )
    status: Optional[str] = Field(
        default=None,
        max_length=32,
        description=(
            "When set, only rows with this evaluation status are retried. "
            "Omit to use the default failed-only or metric-subset statuses."
        ),
    )


class CallImportEvaluationRetryRequest(BaseModel):
    """Body for retrying a subset (or all failed rows) of an evaluation run.

    ``eval_row_ids`` is optional: when ``None`` the retry applies to
    every row in the run that is currently in the ``failed`` state. The
    selection always intersects with the run's actual rows, so unknown
    ids are silently skipped (and surfaced in the response's
    ``skipped`` list with reason ``unknown``).

    The optional ``llm_*`` / ``metric_llm_overrides`` / ``stt_*`` fields
    let the caller swap out the LLM or STT configuration that the
    failed rows were originally evaluated with. When a field is left
    ``None`` the run's existing value is preserved. When a field is
    set, it is persisted onto the run (so a follow-up retry sees the
    new value as the default) and used by the worker on the next
    pass. Providing only one half of provider+model is rejected so
    the worker never ends up with a half-configured run.
    """

    eval_row_ids: Optional[List[UUID]] = Field(
        default=None,
        description=(
            "Restrict the retry to a small explicit subset of evaluation rows. "
            "Prefer ``row_filter`` for select-all. When omitted, every matching "
            "failed row in this run is re-enqueued in pages."
        ),
    )
    row_filter: Optional[CallImportEvaluationRowRetryFilter] = Field(
        default=None,
        description=(
            "Server-side filter for bulk retry (search / status) without "
            "posting every eval_row id."
        ),
    )

    @model_validator(mode="after")
    def _retry_ids_or_filter(self) -> "CallImportEvaluationRetryRequest":
        if self.eval_row_ids and self.row_filter is not None:
            raise ValueError("Pass either eval_row_ids or row_filter, not both.")
        return self

    # --- Metric-subset re-run ---
    # When ``metric_ids`` is set, the retry recomputes ONLY those
    # metrics instead of the whole row, and the new scores are merged
    # into the existing ``metric_scores`` JSON (other metrics'
    # previously-computed values are preserved). This is the path
    # taken by the "Re-run metrics" UI in CallImportEvaluationDetail.
    metric_ids: Optional[List[UUID]] = Field(
        default=None,
        description=(
            "Restrict the retry to a specific subset of metrics. When "
            "set, the worker recomputes only these metrics and merges "
            "the new scores into the row's existing metric_scores "
            "(other metrics' previous values are preserved). When "
            "omitted, the row is fully re-scored as before. Every id "
            "must already be present in the run's selected_metric_ids."
        ),
    )
    include_completed: bool = Field(
        default=False,
        description=(
            "When True, rows whose status is currently 'completed' "
            "become eligible for retry (otherwise only 'failed' rows "
            "are picked up). Required when ``metric_ids`` is set on a "
            "successful row, since otherwise the whole metric-subset "
            "retry would be skipped as 'completed'."
        ),
    )

    # --- LLM overrides ---
    llm_provider: Optional[str] = Field(
        default=None,
        max_length=50,
        description=(
            "Override the run-level LLM provider for this retry (and "
            "future retries). Must be paired with ``llm_model``."
        ),
    )
    llm_model: Optional[str] = Field(
        default=None,
        max_length=100,
        description=(
            "Override the run-level LLM model. Must be paired with "
            "``llm_provider``."
        ),
    )
    llm_credential_id: Optional[UUID] = Field(
        default=None,
        description=(
            "Pin a specific AIProvider credential row for the LLM. "
            "When omitted, the resolver falls back to the org default."
        ),
    )
    llm_config: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Override run-level LLM generation parameters for this retry.",
    )
    metric_llm_overrides: Optional[
        Dict[str, CallImportEvaluationLLMOverride]
    ] = Field(
        default=None,
        description=(
            "Replace the run's per-metric LLM overrides. When omitted, "
            "the existing overrides are kept; when set, this dict "
            "fully replaces them (pass an empty object to clear)."
        ),
    )

    # --- STT overrides ---
    stt_provider: Optional[str] = Field(
        default=None,
        max_length=50,
        description=(
            "Override the run-level STT provider for this retry. Must "
            "be paired with ``stt_model``. Only meaningful when the "
            "run is configured for the diarised transcript source."
        ),
    )
    stt_model: Optional[str] = Field(
        default=None,
        max_length=100,
        description="Override the run-level STT model.",
    )
    stt_credential_id: Optional[UUID] = Field(
        default=None,
        description="Pin a specific credential row for the STT call.",
    )
    # --- LLM diariser overrides ---
    # When set, replace the run-stored diariser configuration for any
    # rows that have to be re-diarised as part of the retry (i.e.
    # ``transcribe_overwrite=True`` or the row never had a diarised
    # transcript). Same provider+model pairing rule as STT.
    diarization_llm_provider: Optional[str] = Field(
        default=None,
        max_length=50,
        description=(
            "Override the run's diariser LLM provider. Must be paired "
            "with ``diarization_llm_model``."
        ),
    )
    diarization_llm_model: Optional[str] = Field(
        default=None,
        max_length=100,
        description="Override the run's diariser LLM model.",
    )
    diarization_llm_credential_id: Optional[UUID] = Field(
        default=None,
        description="Pin a specific credential row for the diariser LLM.",
    )
    diarization_prompt: Optional[str] = Field(
        default=None,
        max_length=10_000,
        description=(
            "Override the run's diariser prompt. Pass an empty string "
            "to clear the override and fall back to the canonical "
            "default; pass None to leave the existing value untouched."
        ),
    )
    inference_mode: Optional[Literal["sync", "batch"]] = Field(
        default=None,
        description=(
            "Bulk full-row retries may opt into provider batch inference. "
            "When omitted on a batch run, bulk retry defaults to batch. "
            "Metric-subset and single-row retries always execute live (sync)."
        ),
    )
    transcribe_overwrite: bool = Field(
        default=False,
        description=(
            "When True, wipe the diarised transcript on every retried "
            "row's source CallImportRow so the (possibly new) STT runs "
            "from scratch. When False, rows that already have a "
            "diarised transcript skip diarisation and only re-evaluate."
        ),
    )
    transcribe_mode: Optional[Literal["stt_llm", "llm_only"]] = Field(
        default=None,
        description=(
            "Override the run's diarisation pipeline mode for this retry. "
            "``stt_llm`` runs STT then an LLM diariser; ``llm_only`` feeds "
            "audio directly to a multimodal diariser LLM."
        ),
    )

    # Telephony credentials for rows that must re-fetch recordings.
    provider: Optional[str] = Field(
        default=None,
        description=(
            "Override the batch's telephony provider for this retry pass. "
            "Must be paired with ``telephony_integration_id``. Omit both "
            "fields to keep the batch's existing pinned credentials."
        ),
    )
    telephony_integration_id: Optional[UUID] = Field(
        default=None,
        description=(
            "Override the telephony credential used when re-fetching "
            "recordings during this retry. Must be paired with "
            "``provider``. Omit both to keep existing credentials; send "
            "both as null for direct-URL retry."
        ),
    )

    @model_validator(mode="after")
    def validate_telephony_credential_mode(self) -> "CallImportEvaluationRetryRequest":
        fields_set = self.model_fields_set
        if (
            "provider" not in fields_set
            and "telephony_integration_id" not in fields_set
        ):
            return self
        has_provider = bool((self.provider or "").strip())
        has_integration = self.telephony_integration_id is not None
        if has_provider != has_integration:
            raise ValueError(
                "provider and telephony_integration_id must both be provided "
                "or both omitted for direct-URL retry."
            )
        return self


class CallImportEvaluationRetrySkippedItem(BaseModel):
    """One entry in the retry response's ``skipped`` list."""

    eval_row_id: UUID
    reason: str = Field(
        ...,
        description=(
            "Why this row was not re-enqueued. Known values: "
            "'unknown' (id not in this run), 'in_progress' "
            "(status is pending/running), 'completed' (already "
            "successful), 'source_row_missing'."
        ),
    )


class CallImportEvaluationRetryResponse(BaseModel):
    """Summary of a retry fan-out request."""

    requeued: int = Field(
        ...,
        description="How many evaluation rows were reset and re-enqueued.",
    )
    transcribe_requeued: int = Field(
        default=0,
        description=(
            "Of those, how many were chained through a diarisation "
            "task first because the diarised transcript was missing "
            "(matches the auto-transcribe behavior of the create-run "
            "endpoint)."
        ),
    )
    skipped: List[CallImportEvaluationRetrySkippedItem] = Field(
        default_factory=list,
        description="Rows the caller asked for that we did not re-enqueue.",
    )


class CallImportEvaluationExportPart(BaseModel):
    part: int
    filename: str
    row_count: int
    byte_size: int
    download_url: Optional[str] = None


class CallImportEvaluationExportRequest(BaseModel):
    format: Literal["csv", "xlsx"] = "csv"
    include_transcripts: bool = True


class CallImportEvaluationExportJobResponse(BaseModel):
    id: UUID
    evaluation_id: UUID
    status: str
    format: str
    include_transcripts: bool
    error_message: Optional[str] = None
    parts: List[CallImportEvaluationExportPart] = Field(default_factory=list)


class CallImportEvaluationBulkActionResponse(BaseModel):
    """Acknowledgement for bulk cancel / force-fail requests accepted off-thread."""

    accepted: bool = True
    target_count: int = Field(
        ...,
        description="How many rows the background worker will process.",
    )
    worker_enqueued: bool = Field(
        default=False,
        description=(
            "True when a background worker was queued (even if target_count is 0, "
            "e.g. diarisation-only abort)."
        ),
    )
    evaluation_id: UUID


class CallImportMetricSummary(BaseModel):
    """Lightweight metric descriptor returned alongside an evaluation."""

    id: UUID
    name: str
    metric_type: Optional[str] = None
    description: Optional[str] = None
    parent_metric_id: Optional[UUID] = None
    selection_mode: Optional[SelectionMode] = None
    # Surfaced so the Flow tab can decide whether to render the
    # Discovered Labels panel next to a multi_label parent. Defaults to
    # False to keep legacy clients (and standalone metrics) unaffected.
    allow_discovery: bool = False
    custom_data_type: Optional[str] = None
    custom_config: Optional[Dict[str, Any]] = None

    model_config = ConfigDict(from_attributes=True)


class EvalBatchJobSummary(BaseModel):
    """One provider batch chunk on an evaluation run."""

    id: UUID
    chunk_index: int = 0
    attempt: int = 1
    provider: str
    model: str
    bucket_key: str = ""
    status: str
    total_rows: int = 0
    succeeded_rows: int = 0
    failed_rows: int = 0
    error_message: Optional[str] = None
    submitted_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class CallImportEvaluationResponse(BaseModel):
    """Parent record describing one evaluation run over a batch."""

    id: UUID
    call_import_id: UUID
    organization_id: UUID
    name: Optional[str] = None
    selected_metric_ids: List[UUID] = Field(default_factory=list)
    # Parent UUID string -> [child UUID string]. Captured at run creation
    # so the UI can rebuild the parent/child tree even after metrics are
    # renamed or deleted. Empty / NULL = no hierarchy was used.
    selected_metric_groups: Optional[Dict[str, List[str]]] = None
    metrics: List[CallImportMetricSummary] = Field(default_factory=list)
    status: str
    total_rows: int
    completed_rows: int
    failed_rows: int
    error_message: Optional[str] = None
    llm_provider: Optional[str] = None
    llm_model: Optional[str] = None
    llm_credential_id: Optional[UUID] = None
    llm_config: Optional[Dict[str, Any]] = None
    metric_llm_overrides: Optional[Dict[str, Any]] = None
    stt_provider: Optional[str] = None
    stt_model: Optional[str] = None
    stt_credential_id: Optional[UUID] = None
    # Run-level LLM diariser config. Surfaced so the UI can show
    # "Diarised via openai/gpt-4o-mini" on the evaluation header and
    # pre-fill the retry modal with the previously-used prompt.
    diarisation_llm_provider: Optional[str] = None
    diarisation_llm_model: Optional[str] = None
    diarisation_llm_credential_id: Optional[UUID] = None
    diarisation_prompt: Optional[str] = None
    # Diarisation pipeline shape this run was created with. ``stt_llm``
    # (default) is the legacy STT-then-LLM-diariser flow; ``llm_only``
    # means the audio was fed directly to a multimodal diariser LLM.
    # Surfaced so the retry modal can preselect the right mode and the
    # eval header can render "Diarised via LLM only (Gemini)" instead of
    # an empty STT label.
    transcribe_mode: Literal["stt_llm", "llm_only"] = "stt_llm"
    # Which transcript column this run scored against. All current runs
    # use diarised; legacy rows may still carry ``production``.
    transcript_source: CallImportEvaluationTranscriptSource = "diarised"
    # Sibling evaluation ids created in the same Run Evaluation request.
    # Populated only on the POST response (and only when the user ticked
    # both Production and Diarised in the modal G�� the backend creates
    # one ``CallImportEvaluation`` per source and links them via this
    # field so the frontend can deep-link to either run). Empty for all
    # other reads.
    sibling_evaluation_ids: List[UUID] = Field(default_factory=list)
    expected_llm_calls_per_row: Optional[int] = Field(
        None,
        description=(
            "Number of distinct LLM API calls made per evaluation row "
            "(one per unique provider/model/config among selected metrics)."
        ),
    )
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    created_by_email: Optional[str] = None
    last_updated_by_email: Optional[str] = None
    # Cached LLM-generated TLDR for the Visualizations tab. Lazily
    # populated by ``POST /evaluations/{eval_id}/insights``; ``None``
    # for runs the user has not summarised yet. ``is_stale`` on the
    # nested object is set by the route, not the model.
    tldr_summary: Optional["EvaluationTldrSummary"] = None
    # Cached LLM-generated user insights for External Audit PDF section 03.
    user_insights: Optional["EvaluationUserInsightsState"] = None
    # Cached per-metric failure clustering for internal diagnostics.
    metric_clusters: Optional["EvaluationMetricClustersState"] = None
    # True when the user opted into top-level metric discovery on the
    # Run Evaluation modal. The frontend uses this to gate the
    # "Discovered metrics" panel on the Flow tab.
    discover_new_metrics: bool = False
    inference_mode: Literal["sync", "batch"] = "sync"
    batch_jobs: List[EvalBatchJobSummary] = Field(default_factory=list)
    batch_queued_rows: Optional[int] = Field(
        default=None,
        description=(
            "Rows lined up for the provider batch and not yet submitted. "
            "Null on synchronous runs."
        ),
    )
    bulk_operation: Optional[
        Literal["abort", "force_fail_pending", "retry"]
    ] = Field(
        default=None,
        description=(
            "When set, a bulk background operation (abort, force-fail pending, "
            "or retry) is still running for this evaluation. Other mutating "
            "actions are rejected until it completes."
        ),
    )

    model_config = ConfigDict(from_attributes=True)


class CallImportEvaluationListResponse(BaseModel):
    """Wrapper for listing evaluations on a single batch."""

    items: List[CallImportEvaluationResponse]
    total: int


class CallImportEvaluationRowResponse(BaseModel):
    """Per-source-row evaluation output (one Metric set applied to one row).

    ``raw_columns``, ``recording_url`` and ``recording_s3_key`` come from
    the parent ``CallImportRow`` so the row-detail panel can show the
    full CSV row metadata + audio without a second round-trip. The UI
    prefers ``recording_s3_key`` (resolved via a presigned URL) over
    ``recording_url`` so playback uses our downloaded copy instead of
    the raw provider URL, which is often expired/auth-gated.
    """

    id: UUID
    evaluation_id: UUID
    call_import_row_id: UUID
    row_index: Optional[int] = None
    # Renamed from ``external_call_id``; same value, mirrors the renamed
    # ``call_import_rows.conversation_id`` column.
    conversation_id: Optional[str] = None
    transcript: Optional[str] = None
    production_transcript: Optional[str] = None
    diarised_transcript: Optional[str] = None
    raw_columns: Optional[Dict[str, Any]] = None
    recording_url: Optional[str] = None
    recording_date: Optional[date] = None
    recording_s3_key: Optional[str] = None
    diarised_transcript_status: Optional[str] = None
    diarised_transcript_error: Optional[str] = None
    status: str
    metric_scores: Dict[str, Any] = Field(default_factory=dict)
    error_message: Optional[str] = None
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    batch_waiting: bool = Field(
        False,
        description=(
            "Row is parked for provider batch inference "
            "(pending with celery_task_id batch-wait)."
        ),
    )

    model_config = ConfigDict(from_attributes=True)


class CallImportEvaluationRowListResponse(BaseModel):
    """Paginated per-row evaluation results."""

    items: List[CallImportEvaluationRowResponse]
    total: int
    page: int
    page_size: int


class CallImportRowSelectionFilter(BaseModel):
    """Server-side row selection for bulk import operations (no id list)."""

    q: Optional[str] = Field(
        default=None,
        max_length=500,
        description="Case-insensitive substring match on conversation_id.",
    )
    diarised_status: Optional[str] = Field(
        default=None,
        max_length=32,
        description="Filter on diarised_transcript_status (pending, running, etc.).",
    )


class CallImportRowBulkDelete(BaseModel):
    """Request body for deleting multiple rows from a call-import batch."""

    row_ids: Optional[List[UUID]] = Field(
        default=None,
        description="Explicit row ids for a small on-page selection.",
    )
    row_filter: Optional[CallImportRowSelectionFilter] = Field(
        default=None,
        description="Delete every row matching the import list filters.",
    )

    @model_validator(mode="after")
    def _require_rows_or_filter(self) -> "CallImportRowBulkDelete":
        if self.row_filter is not None:
            return self
        if not self.row_ids:
            raise ValueError("Provide row_ids or row_filter.")
        return self


class CallImportRowBulkDeleteResponse(BaseModel):
    """Response after a bulk-delete pass over ``CallImportRow`` rows."""

    deleted: int = Field(
        ...,
        description="How many rows were actually removed (unknown ids are skipped).",
    )
    status: Literal["completed", "accepted"] = Field(
        default="completed",
        description=(
            "``accepted`` when deletion was queued to run asynchronously; "
            "``completed`` when rows were removed before the response."
        ),
    )


class CallImportRetryFailedRowsRequest(BaseModel):
    """Optional credential override when re-enqueueing failed import rows."""

    provider: Optional[str] = Field(
        default=None,
        description=(
            "Telephony provider key for this retry pass. Omit together with "
            "``telephony_integration_id`` to download from CSV recording URLs."
        ),
    )
    telephony_integration_id: Optional[UUID] = Field(
        default=None,
        description=(
            "Telephony credential to use for this retry pass. Omit together "
            "with ``provider`` for direct-URL retry."
        ),
    )

    @model_validator(mode="after")
    def validate_credential_mode(self) -> "CallImportRetryFailedRowsRequest":
        has_provider = bool((self.provider or "").strip())
        has_integration = self.telephony_integration_id is not None
        if has_provider != has_integration:
            raise ValueError(
                "provider and telephony_integration_id must both be provided "
                "or both omitted for direct-URL retry."
            )
        return self


class CallImportRetryFailedRowsResponse(BaseModel):
    """Summary of a retry pass over failed call-import rows."""

    requeued: int = Field(
        ...,
        description=(
            "Rows reset to pending and successfully re-enqueued on the "
            "``imports`` worker queue."
        ),
    )
    enqueue_failed: int = Field(
        default=0,
        description=(
            "Rows that were eligible for retry but failed to enqueue again. "
            "These rows are left in ``failed`` with an enqueue error."
        ),
    )
    skipped: int = Field(
        default=0,
        description=(
            "Rows skipped because they were no longer in ``failed`` at retry "
            "time (for example, already retried from another tab)."
        ),
    )


# --- Diarization / Transcription request/response shapes ---


class CallImportTranscribeRequest(BaseModel):
    """Body for kicking off diarization for one or many call-import rows.

    The same shape powers both the per-row endpoint (where ``row_ids``
    is ignored) and the batch-level endpoint. ``only_missing`` is the
    safe default G�� rows with an existing transcript are skipped unless
    ``overwrite_existing`` is set.

    Two modes are supported:

    * ``mode="stt_llm"`` (default) G�� the legacy two-stage pipeline: STT
      produces plain text, an LLM splits it into agent/user turns using
      ``diarization_prompt``. ``stt_provider`` and ``stt_model`` are
      required in this mode.
    * ``mode="llm_only"`` G�� skip STT entirely and hand the recording's
      audio bytes to a multimodal chat model along with
      ``diarization_prompt``. The model both transcribes and diarises in
      a single pass. The STT fields are ignored (and must be omitted /
      null). Only providers whose chat API accepts audio input (OpenAI
      ``gpt-4o-audio-*``, Google Gemini ``1.5/2.0``, OpenRouter models
      with audio input) are usable; other providers will surface a typed
      error on the row.
    """

    mode: Literal["stt_llm", "llm_only"] = Field(
        default="stt_llm",
        description=(
            "Pipeline shape. 'stt_llm' (default) runs STT then an LLM "
            "diariser over the resulting text. 'llm_only' skips STT and "
            "feeds the raw audio to a multimodal LLM together with "
            "``diarization_prompt`` for a single-pass transcribe + "
            "diarise."
        ),
    )
    stt_provider: Optional[str] = Field(
        default=None,
        max_length=50,
        description=(
            "STT provider key, e.g. 'deepgram' or 'openai'. Required when "
            "``mode='stt_llm'``; must be omitted when ``mode='llm_only'``."
        ),
    )
    stt_model: Optional[str] = Field(
        default=None,
        max_length=100,
        description=(
            "STT model name, e.g. 'nova-2' or 'whisper-1'. Required when "
            "``mode='stt_llm'``; must be omitted when ``mode='llm_only'``."
        ),
    )
    credential_id: Optional[UUID] = Field(
        default=None,
        description="Optional AIProvider/Integration row to pin for this run.",
    )
    language: Optional[str] = Field(
        default=None,
        max_length=20,
        description="Optional ISO language hint, e.g. 'en'.",
    )
    only_missing: bool = Field(
        default=True,
        description=(
            "When true, rows with an existing transcript are skipped (the "
            "default safe behavior)."
        ),
    )
    overwrite_existing: bool = Field(
        default=False,
        description=(
            "When true, existing transcripts are replaced. Mutually "
            "exclusive with only_missing."
        ),
    )
    row_ids: Optional[List[UUID]] = Field(
        default=None,
        description=(
            "Restrict the run to a small explicit subset of rows. Prefer "
            "``row_filter`` for cross-page select-all. NULL = every row "
            "in the import (subject to only_missing), walked in pages."
        ),
    )
    row_filter: Optional[CallImportRowSelectionFilter] = Field(
        default=None,
        description=(
            "Retry/diarise/delete rows matching these list filters without "
            "sending every row id from the browser."
        ),
    )
    # --- LLM diariser config ---
    # In ``stt_llm`` mode diarisation runs as a *second* step: STT
    # produces plain text, then this LLM splits it into agent/user
    # turns. In ``llm_only`` mode this same LLM directly receives the
    # audio and the prompt. Both fields are always mandatory because
    # there is no longer a pyannote fallback and ``llm_only`` cannot
    # function without an LLM either.
    diarization_llm_provider: str = Field(
        ...,
        max_length=50,
        description=(
            "LLM provider that diarises the call. In ``stt_llm`` it sees "
            "the STT text; in ``llm_only`` it sees the raw audio."
        ),
    )
    diarization_llm_model: str = Field(
        ...,
        max_length=100,
        description=(
            "LLM model name. In ``llm_only`` mode this must be a model "
            "that accepts audio input (e.g. 'gpt-4o-audio-preview', "
            "'gemini-1.5-pro')."
        ),
    )
    diarization_llm_credential_id: Optional[UUID] = Field(
        default=None,
        description=(
            "Optional AIProvider row to pin for the diarisation LLM."
        ),
    )
    diarization_prompt: Optional[str] = Field(
        default=None,
        max_length=10_000,
        description=(
            "Operator-supplied system prompt for the diariser LLM. "
            "When NULL/empty the worker uses the canonical default "
            "(see ``GET /api/v1/call-imports/diarisation-prompt-default``)."
        ),
    )

    @model_validator(mode="after")
    def _validate_mode_fields(self) -> "CallImportTranscribeRequest":
        """Enforce STT-field presence rules based on ``mode``.

        ``stt_llm`` (default) requires both STT fields G�� the worker
        cannot diarise without a transcript. ``llm_only`` forbids them
        so the API contract makes it clear that the audio is going
        straight to the LLM; passing both would be ambiguous about
        which path the worker should take.
        """
        stt_provider = (self.stt_provider or "").strip() if self.stt_provider else None
        stt_model = (self.stt_model or "").strip() if self.stt_model else None
        if self.mode == "stt_llm":
            if not stt_provider or not stt_model:
                raise ValueError(
                    "stt_provider and stt_model are required when "
                    "mode='stt_llm'."
                )
        else:  # llm_only
            if stt_provider or stt_model:
                raise ValueError(
                    "stt_provider/stt_model must be omitted when "
                    "mode='llm_only'; the LLM consumes the audio "
                    "directly."
                )
        if self.row_ids and self.row_filter is not None:
            raise ValueError("Pass either row_ids or row_filter, not both.")
        return self


class CallImportDiarisationPromptDefaultResponse(BaseModel):
    """Wrapper for the canonical diariser-prompt fetched by the modal."""

    prompt: str = Field(
        ...,
        description=(
            "The exact prompt the worker falls back to when the caller "
            "leaves ``diarization_prompt`` blank. The frontend pre-fills "
            "the textarea with this value so the operator can edit it."
        ),
    )


class CallImportRowIdsResponse(BaseModel):
    """Flat row-id list for cross-page bulk selection.

    Powers the "Select all M rows in this import" affordance on the
    detail page G�� returning only ids keeps the payload tiny so the UI
    can hold the full set in memory even for batches with thousands
    of rows. The frontend then passes those ids straight to the
    existing bulk-delete / bulk-transcribe endpoints.
    """

    ids: List[UUID] = Field(
        default_factory=list,
        description=(
            "Every ``CallImportRow.id`` that matches the ``q`` and "
            "``diarised_status`` filters (or every row when neither is "
            "supplied), sorted by ``row_index``."
        ),
    )
    total: int = Field(
        ...,
        description=(
            "Length of ``ids``. Sent explicitly so callers can show a "
            "count without re-measuring the array."
        ),
    )


class CallImportTranscribeResponse(BaseModel):
    """Summary of a transcribe fan-out request."""

    queued: int = Field(
        ...,
        description=(
            "How many rows were enqueued for diarization. Skipped rows "
            "(missing recording, transcript already present, etc.) are "
            "not counted."
        ),
    )
    skipped_rows: int = Field(
        default=0,
        description="Rows excluded by only_missing or because they had no recording.",
    )
    skipped_reason_counts: Dict[str, int] = Field(
        default_factory=dict,
        description="Per-reason breakdown of skipped rows for the UI to surface.",
    )
    accepted: bool = Field(
        default=False,
        description=(
            "When true, diarization setup was queued to a background worker "
            "and ``queued`` reflects zero until the worker finishes enqueue."
        ),
    )


class CallImportCancelDiarisationRequest(BaseModel):
    """Body for the batch cancel-diarisation endpoint.

    Omit ``row_ids`` (or pass ``null``) to cancel every row in the
    import whose ``diarised_transcript_status`` is currently
    ``pending`` or ``running``. Pass an explicit list to scope the
    cancel to a subset (e.g. the rows the operator selected in the
    UI).
    """

    row_ids: Optional[List[UUID]] = Field(
        default=None,
        description=(
            "Optional subset of CallImportRow UUIDs. ``None`` cancels "
            "every pending / running diarisation in the import."
        ),
    )
    row_filter: Optional[CallImportRowSelectionFilter] = Field(
        default=None,
        description="Cancel diarisation for rows matching import list filters.",
    )

    @model_validator(mode="after")
    def _cancel_ids_or_filter(self) -> "CallImportCancelDiarisationRequest":
        if self.row_ids is not None and self.row_filter is not None:
            raise ValueError("Pass either row_ids or row_filter, not both.")
        return self


class CallImportCancelDiarisationResponse(BaseModel):
    """Summary of a cancel-diarisation request.

    ``cancelled`` counts rows that were actively pending / running
    when the cancel landed and got flipped to ``failed`` with a
    "Cancelled by user" error. ``skipped`` counts rows that were
    requested (or matched the implicit "all rows" filter) but were
    not in a cancellable state G�� typically because they had already
    finished or were never queued for diarisation in the first place.
    """

    cancelled: int = Field(
        ...,
        description=(
            "Rows whose in-flight Celery task was revoked and whose "
            "``diarised_transcript_status`` was flipped to ``failed`` "
            "with a 'Cancelled by user' error message."
        ),
    )
    skipped: int = Field(
        default=0,
        description=(
            "Rows that were requested but not in a cancellable state "
            "(idle / completed / already failed)."
        ),
    )


# --- Per-run aggregation / visualization payloads ---


class CallImportMetricHistogramBucket(BaseModel):
    """One bin of a numeric metric histogram."""

    x0: float
    x1: float
    count: int


class CallImportMetricValueCount(BaseModel):
    """One row of a categorical metric's value frequency table."""

    label: str
    count: int


class CallImportMetricLabelPair(BaseModel):
    """One unordered pair-count cell of a multi-label parent's
    co-occurrence matrix.

    ``a`` and ``b`` are child label names; ``count`` is the number of
    rows on which both labels fired together (intersection size).
    Pairs are emitted with ``a < b`` lexicographically so the matrix
    can be reconstructed without duplicates on the frontend.
    """

    a: str
    b: str
    count: int


class CallImportClassificationFacetCounts(BaseModel):
    """Per-dimension value tallies for Jev classification metrics."""

    yes_no: List[CallImportMetricValueCount] = Field(default_factory=list)
    choice: List[CallImportMetricValueCount] = Field(default_factory=list)
    level: List[CallImportMetricValueCount] = Field(default_factory=list)


class CallImportMetricAggregate(BaseModel):
    """Per-metric aggregate computed from an evaluation run's rows.

    Numeric metrics return summary statistics + histogram buckets;
    categorical / pass-fail / text metrics return the top value counts.
    Both shapes can coexist if a metric mixes types G�� the UI prefers
    histogram when present, falls back to value_counts otherwise.
    """

    metric_id: str
    metric_name: str
    metric_type: Optional[str] = None
    metric_category: str = "quality"
    # True when this aggregate represents a multi-label parent metric
    # (selection_mode == "multi_label" with no parent_metric_id). For
    # those, ``value_counts`` lists per-child label tallies and the
    # rows scored != sum(value_counts.count). The UI uses this flag to
    # force a horizontal bar layout (slices wouldn't sum to 100%) and
    # to label the n-badge as rows scored, not label occurrences.
    is_multi_label_parent: bool = False
    count: int = 0
    skipped_count: int = 0
    error_count: int = 0
    # Numeric stats (None when no numeric values were observed)
    mean: Optional[float] = None
    median: Optional[float] = None
    p25: Optional[float] = None
    p75: Optional[float] = None
    p95: Optional[float] = None
    min: Optional[float] = None
    max: Optional[float] = None
    stddev: Optional[float] = None
    histogram_buckets: List[CallImportMetricHistogramBucket] = Field(
        default_factory=list
    )
    # Micro-averaged WER / CER across scored rows (User WER / User CER).
    # Denominator is production user turns. Agent turns are ignored.
    corpus_wer: Optional[float] = None
    corpus_cer: Optional[float] = None
    value_counts: List[CallImportMetricValueCount] = Field(default_factory=list)
    # Pairwise label intersections for multi-label parent metrics.
    # Empty for everything else. The frontend reconstructs a square
    # symmetric matrix from these unordered pairs and renders the
    # co-occurrence heatmap chart type.
    co_occurrence: List[CallImportMetricLabelPair] = Field(default_factory=list)
    classification_facets: Optional[CallImportClassificationFacetCounts] = None


class MetricPeriodDelta(BaseModel):
    """Week-over-week (or baseline-run) delta for one metric."""

    label: str
    detail: str
    why: Optional[str] = None


class CallImportEvaluationAggregateResponse(BaseModel):
    """Aggregated metric distributions for a single evaluation run."""

    evaluation_id: UUID
    total_rows: int
    completed_rows: int
    failed_rows: int
    metrics: List[CallImportMetricAggregate] = Field(default_factory=list)
    period_deltas: Dict[str, MetricPeriodDelta] = Field(default_factory=dict)
    baseline_evaluation_id: Optional[UUID] = None
    failure_policies_source: Optional[Literal["inferred", "user"]] = Field(
        default=None,
        description=(
            "Whether flagged-rate semantics use user-confirmed failure policies "
            "or inferred defaults from the Failure diagnostics flow."
        ),
    )


# --- LLM-generated TLDR for the Visualizations tab ---



class EvaluatorResultsAggregateResponse(BaseModel):
    """Chart-friendly metric rollups for evaluator results in a suite or scenario scope."""

    scope: str
    suite_id: Optional[UUID] = None
    agent_id: Optional[UUID] = None
    scenario_id: Optional[UUID] = None
    total_rows: int = 0
    completed_rows: int = 0
    failed_rows: int = 0
    metrics: List[CallImportMetricAggregate] = Field(default_factory=list)


class DashboardOpsModelSpend(BaseModel):
    model: str
    role: str
    cost_usd: float = 0


class DashboardOpsCostByAgent(BaseModel):
    agent_id: UUID
    agent_name: str
    llm_usd: float = 0
    stt_usd: float = 0
    tts_usd: float = 0
    total_usd: float = 0
    agent_usd: float = 0
    simulator_usd: float = 0
    judge_usd: float = 0
    models: List[DashboardOpsModelSpend] = Field(default_factory=list)


class DashboardOpsModelDay(BaseModel):
    day: date
    model: str
    cost_usd: float = 0


class DashboardOpsAgentDay(BaseModel):
    day: date
    agent_id: UUID
    role: str
    llm_usd: float = 0
    stt_usd: float = 0
    tts_usd: float = 0


class DashboardOpsToolAgentDay(BaseModel):
    day: date
    agent_id: UUID
    agent_name: str
    calls: int = 0
    errors: int = 0


class DashboardOpsToolByTool(BaseModel):
    agent_id: UUID
    agent_name: str
    tool: str
    calls: int = 0
    errors: int = 0


class DashboardOpsToolCallsPerRun(BaseModel):
    agent_id: UUID
    agent_name: str
    runs: int = 0
    calls: int = 0
    avg_per_run: float = 0


class DashboardOpsProviderTotal(BaseModel):
    provider: str
    calls: int = 0


class DashboardOpsProviderDay(BaseModel):
    day: date
    provider: str
    calls: int = 0


class DashboardOpsProviderAgent(BaseModel):
    agent_id: UUID
    agent_name: str
    provider: str
    calls: int = 0


class DashboardOpsModelLayer(BaseModel):
    model: str
    usage_kind: str
    cost_usd: float = 0
    usd_per_minute: Optional[float] = None
    usd_per_million_tokens: Optional[float] = None


class DashboardOpsRunDay(BaseModel):
    day: date
    completed: int = 0
    failed: int = 0
    duration_seconds: float = 0
    duration_count: int = 0


class DashboardOpsScoreDay(BaseModel):
    day: date
    metric_id: str
    score_sum: float = 0
    score_count: int = 0


class DashboardOpsAgentMetricCount(BaseModel):
    agent_id: UUID
    metric_count: int = 0


class DashboardOpsDurationBucket(BaseModel):
    start_seconds: int
    end_seconds: int
    count: int = 0


class DashboardOpsScenarioMetricMean(BaseModel):
    scenario_id: UUID
    mean: float
    scored: int = 0


class EvaluatorResultsDashboardOpsResponse(BaseModel):
    """Cost, tool calls, daily run series, score summaries, and the agent tree."""

    cost_by_agent: List[DashboardOpsCostByAgent] = Field(default_factory=list)
    cost_by_model_day: List[DashboardOpsModelDay] = Field(default_factory=list)
    cost_by_agent_day: List[DashboardOpsAgentDay] = Field(default_factory=list)
    model_layers: List[DashboardOpsModelLayer] = Field(default_factory=list)
    tool_calls_by_agent_day: List[DashboardOpsToolAgentDay] = Field(default_factory=list)
    tool_calls_by_tool: List[DashboardOpsToolByTool] = Field(default_factory=list)
    tool_calls_per_run: List[DashboardOpsToolCallsPerRun] = Field(default_factory=list)
    providers: List[DashboardOpsProviderTotal] = Field(default_factory=list)
    provider_by_day: List[DashboardOpsProviderDay] = Field(default_factory=list)
    provider_by_agent: List[DashboardOpsProviderAgent] = Field(default_factory=list)
    calls_with_no_tools: int = 0
    run_days: List[DashboardOpsRunDay] = Field(default_factory=list)
    score_days: List[DashboardOpsScoreDay] = Field(default_factory=list)
    total_rows: int = 0
    completed_rows: int = 0
    failed_rows: int = 0
    metrics: List[CallImportMetricAggregate] = Field(default_factory=list)
    agents: List[EvaluatorResultsAgentSummary] = Field(default_factory=list)
    agent_metric_counts: List[DashboardOpsAgentMetricCount] = Field(default_factory=list)
    duration_buckets: List[DashboardOpsDurationBucket] = Field(default_factory=list)
    scenario_metric_means: List[DashboardOpsScenarioMetricMean] = Field(default_factory=list)


# --- LLM-generated TLDR for the Visualizations tab ---



class EvaluationTldrSummary(BaseModel):
    """Cached LLM-generated narrative + bullet patterns for an eval run.

    Persisted on ``CallImportEvaluation.tldr_summary`` (JSONB) and
    rendered above the per-metric charts. ``generated_at_completed_rows``
    is the snapshot of ``completed_rows`` at the time the summary was
    written; the API compares it against the current count to flag
    ``is_stale`` so the UI can prompt for a regenerate.
    """

    narrative: str
    patterns: List[str] = Field(default_factory=list)
    metric_insights: Dict[str, str] = Field(default_factory=dict)
    generated_at: datetime
    generated_at_completed_rows: int = 0
    provider: Optional[str] = None
    model: Optional[str] = None
    is_stale: bool = False


class EvaluationInsightsRequest(BaseModel):
    """Body for ``POST /evaluations/{eval_id}/insights``.

    All fields are optional. When ``provider``/``model`` are unset the
    backend resolves the org's first active OpenAI/Anthropic/Google
    provider (mirroring the Prompt Partials AI-generate flow) so
    callers that don't care can simply post ``{}``.
    """

    regenerate: bool = False
    provider: Optional[str] = None
    model: Optional[str] = Field(default=None, min_length=1)
    credential_id: Optional[UUID] = None
    max_llm_calls: Optional[int] = Field(
        default=None,
        ge=20,
        le=500,
        description=(
            "Legacy LLM budget field (ignored for full-corpus batched insights). "
            "Defaults to 200 when omitted."
        ),
    )
    transcript_source: Optional[Literal["diarised", "production"]] = Field(
        default="diarised",
        description="Which transcript text to send to the user-insights LLM.",
    )


class UserInsightCategory(BaseModel):
    label: str
    count: int
    share_pct: float


class UserInsightEvidenceTurn(BaseModel):
    speaker: str
    text: str


class UserInsightEvidence(BaseModel):
    conversation_id: Optional[str] = None
    quote: str
    turns: List[UserInsightEvidenceTurn] = Field(default_factory=list)


class EvaluationUserInsightItem(BaseModel):
    id: str
    title: str
    categories: List[UserInsightCategory] = Field(default_factory=list)
    observation: str
    evidence: UserInsightEvidence


class EvaluationUserInsightsState(BaseModel):
    """Cached map-reduce LLM user insights for an evaluation run."""

    status: Literal["idle", "running", "completed", "failed", "cancelled"] = "idle"
    insights: List[EvaluationUserInsightItem] = Field(default_factory=list)
    overview: Optional[str] = None
    generated_at: Optional[datetime] = None
    generated_at_completed_rows: int = 0
    progress: Optional[Dict[str, Any]] = None
    provider: Optional[str] = None
    model: Optional[str] = None
    llm_calls_used: int = 0
    max_llm_calls: Optional[int] = None
    error_message: Optional[str] = None
    is_stale: bool = False
    heartbeat_stale: bool = Field(
        default=False,
        description=(
            "True when a ``running`` job has not been updated by a worker for "
            "long enough that it is almost certainly abandoned."
        ),
    )
    transcript_source: Optional[Literal["diarised", "production"]] = None


class EvaluationUserInsightsRequest(BaseModel):
    """Body for ``POST /evaluations/{eval_id}/user-insights``."""

    regenerate: bool = False
    force: bool = False
    resume: bool = False
    provider: Optional[str] = None
    model: Optional[str] = Field(default=None, min_length=1)
    credential_id: Optional[UUID] = None
    max_llm_calls: Optional[int] = Field(default=None, ge=20, le=500)
    transcript_source: Optional[Literal["diarised", "production"]] = Field(
        default="diarised",
        description="Which transcript text to send to the insights LLM.",
    )


MetricClusterGapLabel = Literal[
    "LOGIC_GAP",
    "UNDERSPEC",
    "EXISTS_NO_TRIGGER",
    "MISSING",
]

FailurePolicyNumericOp = Literal["lt", "lte", "gt", "gte"]


class MetricFailurePolicy(BaseModel):
    """Per-metric definition of which scores count as failures for this evaluation."""

    metric_id: str
    failure_values: List[str] = Field(
        default_factory=list,
        description="Normalized lowercase labels that count as failure (single-choice, enum, boolean-as-category).",
    )
    failure_child_names: List[str] = Field(
        default_factory=list,
        description="Child label names that count as failure for multi_label parents.",
    )
    numeric_rule: Optional[Dict[str, Any]] = Field(
        default=None,
        description='Numeric failure rule, e.g. {"op": "lt", "threshold": 0.5}.',
    )


class MetricFailurePolicyValueCount(BaseModel):
    label: str
    count: int = 0


class MetricFailurePolicyMetricPreview(BaseModel):
    metric_id: str
    metric_name: str
    metric_type: Optional[str] = None
    selection_mode: Optional[str] = None
    is_multi_label_parent: bool = False
    value_counts: List[MetricFailurePolicyValueCount] = Field(default_factory=list)
    child_names: List[str] = Field(default_factory=list)
    row_count_by_value: Dict[str, int] = Field(default_factory=dict)
    suggested_policy: MetricFailurePolicy
    effective_policy: MetricFailurePolicy


class MetricFailurePoliciesResponse(BaseModel):
    previews: List[MetricFailurePolicyMetricPreview] = Field(default_factory=list)
    policies: Dict[str, MetricFailurePolicy] = Field(default_factory=dict)
    source: Literal["inferred", "user"] = "inferred"
    updated_at: Optional[datetime] = None


class MetricFailurePoliciesSaveRequest(BaseModel):
    policies: Dict[str, MetricFailurePolicy] = Field(default_factory=dict)
    source: Literal["user"] = "user"


class MetricClusterEvidenceTurn(BaseModel):
    speaker: str
    text: str


class MetricClusterEvidence(BaseModel):
    conversation_id: Optional[str] = None
    evaluation_row_id: Optional[UUID] = None
    quote: str = ""
    turns: List[MetricClusterEvidenceTurn] = Field(default_factory=list)


class MetricSubCluster(BaseModel):
    id: Optional[str] = None
    label: str
    count: int = 0
    share_pct: float = 0.0


class MetricCluster(BaseModel):
    id: str
    label: str
    gap_label: MetricClusterGapLabel
    level: int = 1
    count: int = 0
    share_pct: float = 0.0
    sub_clusters: List[MetricSubCluster] = Field(default_factory=list)
    observation: str = ""
    failure_reason: str = ""
    evidence: MetricClusterEvidence = Field(default_factory=MetricClusterEvidence)
    is_discovered: bool = False


class MetricClusterGroup(BaseModel):
    metric_id: str
    metric_name: str
    flagged_count: int = 0
    failure_reason: str = ""
    clusters: List[MetricCluster] = Field(default_factory=list)


class DiscoveredProblemCluster(BaseModel):
    id: str
    label: str
    gap_label: MetricClusterGapLabel
    count: int = 0
    share_pct: float = 0.0
    observation: str = ""
    failure_reason: str = ""
    evidence: MetricClusterEvidence = Field(default_factory=MetricClusterEvidence)


class RcaRepeatedPatternRow(BaseModel):
    metric_id: str
    metric_name: str
    top_rca_patterns: str = ""
    evidence_share_pct: float = 0.0
    evidence_calls: int = 0
    evidence_cluster_count: int = 0
    failure_reason: str = ""


class RcaMetricHotspotRow(BaseModel):
    metric_id: str
    metric_name: str
    description: str = ""
    metric_rate_pct: float = 0.0
    flagged_calls: int = 0


class RcaPromptAreaRow(BaseModel):
    label: str
    share_pct: float = 0.0
    gap_label: MetricClusterGapLabel


class MetricClustersRcaSummary(BaseModel):
    total_clusters: int = 0
    total_clustered_instances: int = 0
    total_flagged_instances: int = 0
    analysed_calls: int = 0
    repeated_patterns: List[RcaRepeatedPatternRow] = Field(default_factory=list)
    metric_hotspots: List[RcaMetricHotspotRow] = Field(default_factory=list)
    prompt_areas: List[RcaPromptAreaRow] = Field(default_factory=list)


class MetricClusterGenerationScope(BaseModel):
    """Snapshot of agent/scenario/date scope used for a cluster generation run."""

    agent_id: UUID
    agent_name: Optional[str] = None
    scenario_ids: List[str] = Field(default_factory=list)
    scenario_names: List[str] = Field(default_factory=list)
    since: Optional[datetime] = None
    until: Optional[datetime] = None
    eligible_call_count: int = 0
    selected_call_count: int = 0


class EvaluatorResultClusterScopeSummary(BaseModel):
    """Workspace cluster report keyed by agent/scenario/date scope."""

    job_id: UUID
    scope_key: str
    generation_scope: MetricClusterGenerationScope
    status: Literal["idle", "running", "completed", "failed", "cancelled"] = "idle"
    generated_at: Optional[datetime] = None
    is_stale: bool = False
    has_results: bool = False


class EvaluatorResultClusterScopeListResponse(BaseModel):
    items: List[EvaluatorResultClusterScopeSummary] = Field(default_factory=list)


class EvaluationMetricClustersState(BaseModel):
    """Cached per-metric failure clustering for internal diagnostics."""

    status: Literal["idle", "running", "completed", "failed", "cancelled"] = "idle"
    groups: List[MetricClusterGroup] = Field(default_factory=list)
    discovered_problems: List[DiscoveredProblemCluster] = Field(
        default_factory=list
    )
    overview: Optional[str] = None
    generated_at: Optional[datetime] = None
    generated_at_completed_rows: int = 0
    progress: Optional[Dict[str, Any]] = None
    provider: Optional[str] = None
    model: Optional[str] = None
    llm_calls_used: int = 0
    max_llm_calls: Optional[int] = None
    error_message: Optional[str] = None
    is_stale: bool = False
    heartbeat_stale: bool = Field(
        default=False,
        description=(
            "True when a ``running`` job has not been updated by a worker for "
            "long enough that it is almost certainly abandoned. The UI offers "
            "Resume instead of waiting on Stop."
        ),
    )
    selected_evaluation_row_ids: List[str] = Field(
        default_factory=list,
        description="Evaluation row IDs included in the last clustering run.",
    )
    failure_policies: Dict[str, MetricFailurePolicy] = Field(default_factory=dict)
    failure_policies_source: Literal["inferred", "user"] = "inferred"
    failure_policies_updated_at: Optional[datetime] = None
    rca_summary: Optional[MetricClustersRcaSummary] = None
    generation_scope: Optional[MetricClusterGenerationScope] = None


class MetricClusterEligibleRow(BaseModel):
    """Completed evaluation row with at least one flagged quality metric."""

    evaluation_row_id: UUID
    conversation_id: Optional[str] = None
    row_index: Optional[int] = None
    flagged_metric_names: List[str] = Field(default_factory=list)


class MetricClusterEligibleRowsResponse(BaseModel):
    items: List[MetricClusterEligibleRow] = Field(default_factory=list)
    total: int = 0


class PromptImprovementSuggestion(BaseModel):
    """One LLM-generated prompt edit to address a failure cluster."""

    id: str
    metric_id: str
    metric_name: str
    cluster_id: str
    cluster_label: str
    gap_label: MetricClusterGapLabel
    share_pct: float = 0.0
    priority: Literal["high", "medium", "low"] = "medium"
    change_type: Literal["edit", "add"] = "add"
    target_section: str = ""
    anchor_excerpt: str = ""
    current_gap: str = ""
    suggested_text: str = ""
    rationale: str = ""
    flow_node_id: str = ""
    flow_node_label: str = ""
    review_status: Literal["pending", "accepted", "rejected", "applied"] = "pending"
    edited_text: Optional[str] = None


class EvaluationPromptImprovementsState(BaseModel):
    """Cached prompt improvement suggestions for an evaluation run."""

    status: Literal["idle", "running", "completed", "failed", "cancelled"] = "idle"
    imported_agent_id: Optional[str] = None
    imported_agent_name: Optional[str] = None
    suggestions: List[PromptImprovementSuggestion] = Field(default_factory=list)
    overview: Optional[str] = None
    generated_at: Optional[datetime] = None
    generated_at_completed_rows: int = 0
    provider: Optional[str] = None
    model: Optional[str] = None
    error_message: Optional[str] = None
    is_stale: bool = False
    heartbeat_stale: bool = Field(
        default=False,
        description=(
            "True when a ``running`` job has not been updated by a worker for "
            "long enough that it is almost certainly abandoned."
        ),
    )
    require_review: bool = True
    progress: Optional[Dict[str, Any]] = None


class EvaluationPromptImprovementsRequest(BaseModel):
    """Body for ``POST /evaluations/{eval_id}/prompt-improvements``."""

    imported_agent_id: Optional[UUID] = None
    regenerate: bool = False
    force: bool = False
    resume: bool = False
    provider: Optional[str] = None
    model: Optional[str] = None
    credential_id: Optional[UUID] = None


class PromptImprovementReviewUpdate(BaseModel):
    suggestion_id: str
    review_status: Literal["pending", "accepted", "rejected"]
    edited_text: Optional[str] = None


class PromptPushConfirm(BaseModel):
    confirm: str
    push_to_live: bool = True


class PromptPushPreviewResponse(BaseModel):
    base_prompt: str
    live_prompt: str = ""
    composed_prompt: str
    saved_prompt_matches_live: Optional[bool] = None
    imported_agent_name: Optional[str] = None
    imported_agent_id: Optional[str] = None
    relinked_imported_agent: bool = False
    partial_current_version: int = 1
    partial_next_version: int = 1
    accepted_count: int = 0
    rejected_count: int = 0
    pending_count: int = 0
    require_review: bool = True
    can_push: bool = False
    can_save_version: bool = False
    block_reason: Optional[str] = None
    save_block_reason: Optional[str] = None
    provider: Optional[str] = None
    external_agent_id: Optional[str] = None
    external_agent_name: Optional[str] = None


class PromptVersionPushPreviewResponse(BaseModel):
    live_prompt: str
    version_prompt: str
    version: int
    provider: Optional[str] = None
    external_agent_id: Optional[str] = None
    external_agent_name: Optional[str] = None
    can_push: bool = False
    block_reason: Optional[str] = None
    drift_warning: Optional[str] = None
    is_current_version: bool = False


class EvaluationMetricClustersRequest(BaseModel):
    """Body for ``POST /evaluations/{eval_id}/metric-clusters``."""

    regenerate: bool = False
    force: bool = False
    resume: bool = False
    provider: Optional[str] = None
    model: Optional[str] = Field(default=None, min_length=1)
    credential_id: Optional[UUID] = None
    max_llm_calls: Optional[int] = Field(default=None, ge=20, le=500)
    transcript_source: Optional[Literal["diarised", "production"]] = Field(
        default="diarised",
        description="Which transcript text to send to the clustering LLM.",
    )
    evaluation_row_ids: Optional[List[UUID]] = Field(
        default=None,
        description=(
            "Subset of completed evaluation row IDs to cluster. When omitted, "
            "all completed rows with at least one flagged quality metric are used."
        ),
    )
    row_limit: Optional[int] = Field(
        default=None,
        ge=1,
        description=(
            "Use the first N eligible rows (by row order). Mutually exclusive "
            "with evaluation_row_ids."
        ),
    )
    failure_policies: Optional[Dict[str, MetricFailurePolicy]] = Field(
        default=None,
        description="Per-metric failure policies confirmed in the cluster modal.",
    )


# Resolve the forward reference on ``CallImportEvaluationResponse``
# (defined further up the file) now that ``EvaluationTldrSummary``
# exists. Without this Pydantic raises at first ``.model_validate``
# because the string annotation can't be evaluated.
CallImportEvaluationResponse.model_rebuild()


# --- Cross-run insights for a CallImport batch ---


class CallImportInsightsRunPoint(BaseModel):
    """One run's mean for a metric, used to render trend lines."""

    evaluation_id: UUID
    name: Optional[str] = None
    created_at: datetime
    mean: Optional[float] = None
    completed_rows: int = 0


class CallImportInsightsMetric(BaseModel):
    """Per-metric history across every evaluation run on this import."""

    metric_id: str
    metric_name: str
    metric_type: Optional[str] = None
    latest: Optional[CallImportMetricAggregate] = None
    trend: List[CallImportInsightsRunPoint] = Field(default_factory=list)


class CallImportInsightsResponse(BaseModel):
    """Aggregated cross-run signals for a single call-import batch."""

    call_import_id: UUID
    total_rows: int
    rows_with_transcript: int
    rows_without_transcript: int
    transcript_source_counts: Dict[str, int] = Field(default_factory=dict)
    evaluation_count: int = 0
    metrics: List[CallImportInsightsMetric] = Field(default_factory=list)


# --- Flow chart visualization for hierarchical metrics ---


class MetricFlowNode(BaseModel):
    """One step in the LLM-inferred temporal flow for a parent metric.

    Represents a child sub-metric label. ``count`` is the number of rows
    in the evaluation where this child appears anywhere in its
    ``sequence`` array. ``is_terminal`` is set when the child is the
    last entry in a meaningful fraction of those sequences.

    ``is_discovered`` is set when the node represents an LLM-discovered
    candidate (parent has ``allow_discovery=true``) rather than a
    user-defined child. The id of a discovered node is prefixed with
    ``disc:`` so it can't collide with real child UUIDs.
    """

    id: str
    label: str
    count: int = 0
    is_terminal: bool = False
    is_discovered: bool = False


class MetricFlowEdge(BaseModel):
    """One directed transition between two children across all rows.

    ``count`` is the number of rows where ``source`` immediately
    precedes ``target`` in the sequence. The synthetic ``START`` node
    is used as the ``source`` for the first child in every sequence.
    """

    source: str
    target: str
    count: int = 0


class MetricFlowResponse(BaseModel):
    """Aggregate flow diagram payload for a single parent metric."""

    parent_metric_id: str
    parent_metric_name: str
    selection_mode: Optional[SelectionMode] = None
    nodes: List[MetricFlowNode] = Field(default_factory=list)
    edges: List[MetricFlowEdge] = Field(default_factory=list)
    total_rows: int = 0
    rows_with_sequence: int = 0


class DiscoveredLabelItem(BaseModel):
    """One LLM-discovered candidate sub-label aggregated across rows.

    ``key`` is the slugified label identifier (matches what appears in
    ``sequence`` entries). ``count`` is the number of rows in the
    evaluation that emitted this slug. ``sample_rationale`` is the
    first non-empty rationale captured from any row (back-compat
    field, identical to ``examples[0]`` when present). ``examples``
    holds up to 3 distinct rationales G�� the UI surfaces 2 of them as
    ``Examples:`` in the rubric on Promote, with the third kept as
    headroom in case the first is unhelpful.
    """

    key: str
    name: str
    description: Optional[str] = None
    sample_rationale: Optional[str] = None
    examples: List[str] = Field(default_factory=list, max_length=3)
    count: int = 0


class DiscoveredLabelsResponse(BaseModel):
    """List of discovered candidate sub-labels for a parent metric."""

    parent_metric_id: str
    items: List[DiscoveredLabelItem] = Field(default_factory=list)


class DiscoveredLabelMergeRequest(BaseModel):
    """Body for POST /evaluations/{eval_id}/discovered-labels/merge.

    Rewrites every row's ``metric_scores[parent_id].discovered_labels``
    entries whose key is ``from_key`` to use ``to_key`` instead, so the
    user can collapse near-duplicate candidates ("On Hold" / "Customer
    Put On Hold") into a single promoted child.
    """

    parent_metric_id: UUID
    from_key: str = Field(..., min_length=1, max_length=120)
    to_key: str = Field(..., min_length=1, max_length=120)


class DiscoveredLabelDeleteRequest(BaseModel):
    """Body for POST /evaluations/{eval_id}/discovered-labels/delete.

    Strips a candidate sub-label from every row's
    ``discovered_labels`` list AND from each row's ``sequence`` array,
    then tombstones the slug at the evaluation level so workers
    finishing later can't re-introduce it. Use for gibberish or
    irrelevant candidates the LLM proposed; for near-duplicates that
    you want to keep but unify, use the merge endpoint instead.
    """

    parent_metric_id: UUID
    key: str = Field(..., min_length=1, max_length=120)


class PromoteDiscoveredChildRequest(BaseModel):
    """Body for POST /metrics/{parent_id}/children/from-discovered.

    ``key`` is the slug under which the candidate is currently stored
    on per-row ``metric_scores``. The newly-created child Metric's
    name is normalized so ``slugify(name) == key``, which keeps every
    already-scored row's ``sequence`` array resolvable against the
    promoted child without a backfill.
    """

    key: str = Field(..., min_length=1, max_length=120)
    name: str = Field(..., min_length=1, max_length=120)
    description: Optional[str] = Field(default=None, max_length=METRIC_RUBRIC_TEXT_MAX_LENGTH)
    # Default True: when promoting a discovered label we want the new
    # sub-metric to always capture rationales going forward, since the
    # candidate was itself proposed *with* a rationale and the user
    # almost always wants to see why future rows hit it. Explicit False
    # keeps the original opt-in behavior available for callers that
    # don't care about rationales.
    capture_rationale: bool = True


# --- Discovered top-level metrics (per-evaluation discovery) ---
#
# Parallel to ``DiscoveredLabelItem`` / merge / delete / promote G�� but
# scoped to the evaluation as a whole, not to a parent category metric.
# Used by the "Discovered metrics" panel at the top of the evaluation
# detail Flow tab when ``CallImportEvaluation.discover_new_metrics``
# is true.


# The promote endpoint accepts these three suggested types; "category"
# creates a parent (no children yet) that the user can later extend in
# the Metrics page.
DiscoveredMetricSuggestedType = Literal["boolean", "rating", "category"]


class DiscoveredMetricItem(BaseModel):
    """One LLM-discovered candidate top-level metric aggregated across rows.

    Mirrors :class:`DiscoveredLabelItem` but at the evaluation level
    (no ``parent_metric_id``). ``suggested_type`` is the LLM's guess at
    the best representation; the promote flow lets the user override
    it before creating the real :class:`Metric` row.
    """

    key: str
    name: str
    description: Optional[str] = None
    suggested_type: DiscoveredMetricSuggestedType = "boolean"
    sample_rationale: Optional[str] = None
    examples: List[str] = Field(default_factory=list, max_length=3)
    count: int = 0


class DiscoveredMetricsResponse(BaseModel):
    """List of discovered candidate top-level metrics for an evaluation."""

    evaluation_id: UUID
    items: List[DiscoveredMetricItem] = Field(default_factory=list)


class DiscoveredMetricMergeRequest(BaseModel):
    """Body for POST /evaluations/{eval_id}/discovered-metrics/merge.

    Rewrites every row's ``metric_scores["__discovered_metrics__"]``
    entries whose key is ``from_key`` to use ``to_key`` instead, and
    records the redirect in ``CallImportEvaluation.discovered_metric_aliases``
    so workers finishing later can't resurrect the merged-out slug.
    """

    from_key: str = Field(..., min_length=1, max_length=120)
    to_key: str = Field(..., min_length=1, max_length=120)


class DiscoveredMetricDeleteRequest(BaseModel):
    """Body for POST /evaluations/{eval_id}/discovered-metrics/delete.

    Strips a candidate from every row's
    ``metric_scores["__discovered_metrics__"]`` list and tombstones
    the slug at the evaluation level (empty-string alias) so workers
    finishing later can't re-introduce it.
    """

    key: str = Field(..., min_length=1, max_length=120)


class PromoteDiscoveredMetricRequest(BaseModel):
    """Body for POST /metrics/from-discovered.

    Creates a standalone :class:`Metric` (``parent_metric_id=None``)
    from an LLM-discovered candidate. The new metric's name is
    normalized so ``slugify(name) == key`` to keep already-scored row
    payloads resolvable against the promoted metric. ``metric_type``
    selects how the new metric will be scored on future runs;
    ``"category"`` creates a ``multi_label`` parent with no children
    (the user adds children via the existing Metrics page).
    """

    key: str = Field(..., min_length=1, max_length=120)
    name: str = Field(..., min_length=1, max_length=120)
    description: Optional[str] = Field(default=None, max_length=METRIC_RUBRIC_TEXT_MAX_LENGTH)
    metric_type: DiscoveredMetricSuggestedType = "boolean"
    capture_rationale: bool = True
    # Optional per-type config knobs passed through to ``Metric.custom_config``.
    # For ``rating`` the frontend can supply {"min": 1, "max": 5}; for
    # ``boolean`` / ``category`` the field is typically empty.
    custom_config: Optional[Dict[str, Any]] = None


# --- Workspace Schemas ---


class WorkspaceBase(BaseModel):
    """Shared fields for workspace create/update payloads."""

    name: str = Field(..., min_length=1, max_length=255)


class WorkspaceCreate(WorkspaceBase):
    """Body for POST /workspaces."""

    # Optional: derived from name when omitted; uniqueness is per-org.
    slug: Optional[str] = Field(
        default=None, min_length=1, max_length=255
    )


class WorkspaceUpdate(BaseModel):
    """Body for PATCH /workspaces/{id} (rename and/or org-admin activation)."""

    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    is_active: Optional[bool] = None


class WorkspaceResponse(BaseModel):
    """Response schema for a single workspace."""

    id: UUID
    organization_id: UUID
    name: str
    slug: str
    is_default: bool
    is_active: bool = True
    created_at: datetime
    updated_at: datetime
    role_id: Optional[UUID] = None
    role_name: Optional[str] = None
    capabilities: List[str] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)


class WorkspaceRoleBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    capabilities: List[str] = Field(default_factory=list)


class WorkspaceRoleCreate(WorkspaceRoleBase):
    pass


class WorkspaceRoleUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    description: Optional[str] = None
    capabilities: Optional[List[str]] = None


class WorkspaceRoleResponse(BaseModel):
    id: UUID
    organization_id: UUID
    name: str
    description: Optional[str] = None
    capabilities: List[str]
    is_system: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class WorkspaceMemberResponse(BaseModel):
    id: UUID
    workspace_id: UUID
    user_id: UUID
    role_id: UUID
    role_name: str
    user_email: str
    user_name: Optional[str] = None
    added_by_user_id: Optional[UUID] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class WorkspaceMemberCreate(BaseModel):
    user_id: UUID
    role_id: UUID


class WorkspaceMemberUpdate(BaseModel):
    role_id: UUID


class CapabilityInfoResponse(BaseModel):
    key: str
    label: str


class CapabilityDomainResponse(BaseModel):
    key: str
    label: str
    capabilities: List[CapabilityInfoResponse]


# ============================================
# Harbor simulation runs
# ============================================

SimulationSuccessCriteriaKind = Literal[
    "boolean",
    "rating",
    "number",
    "enum",
    "category_single",
    "category_multi",
    "classification",
    "text",
]
SimulationSuccessWhen = Literal["yes", "no"]
SimulationNumericOp = Literal["lt", "lte", "gt", "gte"]


class MetricSuccessCriterionLabelRule(BaseModel):
    child_id: UUID
    expect: SimulationSuccessWhen


class MetricSuccessCriterionClassificationNoul(BaseModel):
    success_when: SimulationSuccessWhen


class MetricSuccessCriterionClassificationChoice(BaseModel):
    success_values: List[str] = Field(..., min_length=1)


class MetricSuccessCriterionClassificationScore(BaseModel):
    success_values: List[str] = Field(..., min_length=1)


class MetricSuccessCriterionClassificationQuestions(BaseModel):
    noul: Optional[MetricSuccessCriterionClassificationNoul] = None
    choice: Optional[MetricSuccessCriterionClassificationChoice] = None
    score: Optional[MetricSuccessCriterionClassificationScore] = None


class MetricSuccessCriterion(BaseModel):
    metric_id: UUID
    kind: SimulationSuccessCriteriaKind
    success_when: Optional[SimulationSuccessWhen] = None
    op: Optional[SimulationNumericOp] = None
    threshold: Optional[float] = None
    success_values: Optional[List[str]] = None
    label_rules: Optional[List[MetricSuccessCriterionLabelRule]] = None
    questions: Optional[MetricSuccessCriterionClassificationQuestions] = None


class SimulationRunCreate(BaseModel):
    agent_id: UUID
    name: Optional[str] = None
    scenario_ids: List[UUID] = Field(..., min_length=1)
    persona_ids: List[UUID] = Field(..., min_length=1)
    metric_ids: Optional[List[UUID]] = Field(None, min_length=1)
    metric_success_criteria: Optional[List[MetricSuccessCriterion]] = None
    n_attempts: int = Field(1, ge=1, le=10)
    n_concurrent: int = Field(4, ge=1, le=32)
    pass_threshold: float = Field(0.7, ge=0.0, le=1.0)
    production_llm_provider: Optional[str] = None
    production_llm_model: Optional[str] = None
    test_llm_provider: Optional[str] = None
    test_llm_model: Optional[str] = None

    @model_validator(mode="after")
    def _llm_overrides_paired(self):
        for leg in ("production", "test"):
            provider = getattr(self, f"{leg}_llm_provider")
            model = getattr(self, f"{leg}_llm_model")
            if bool((provider or "").strip()) != bool((model or "").strip()):
                raise ValueError(f"{leg}_llm_provider and {leg}_llm_model must be set together")
        return self

    @model_validator(mode="after")
    def _criteria_requires_metrics(self):
        if self.metric_success_criteria:
            if not self.metric_ids:
                raise ValueError("metric_ids is required when metric_success_criteria is set")
            expected = {str(m) for m in self.metric_ids}
            seen = {str(c.metric_id) for c in self.metric_success_criteria}
            if seen != expected:
                raise ValueError(
                    "metric_success_criteria must include exactly one rule per selected metric_id"
                )
        return self


class SimulationRunRename(BaseModel):
    """New display name. Blank clears it back to the default run title."""

    name: Optional[str] = Field(None, max_length=200)

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class SimulationRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    run_id: str
    agent_id: UUID
    name: Optional[str] = None
    scenario_ids: List[UUID] = []
    persona_ids: List[UUID] = []
    metric_ids: Optional[List[UUID]] = None
    metric_success_criteria: Optional[List[MetricSuccessCriterion]] = None
    n_attempts: int
    n_concurrent: int
    pass_threshold: float
    production_llm_provider: Optional[str] = None
    production_llm_model: Optional[str] = None
    test_llm_provider: Optional[str] = None
    test_llm_model: Optional[str] = None
    resolved_llms: Optional[Dict[str, Any]] = None
    status: str
    expected_trials: int
    completed_trials: int
    failed_trials: int
    summary: Optional[Dict[str, Any]] = None
    error_message: Optional[str] = None
    harbor_job_name: Optional[str] = None
    has_artifacts: bool = False
    cancel_requested: bool = False
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    created_by: Optional[str] = None


class SimulationTrialResponse(BaseModel):
    id: UUID
    result_id: str
    harbor_trial_name: Optional[str] = None
    scenario_id: Optional[UUID] = None
    scenario_name: Optional[str] = None
    persona_id: Optional[UUID] = None
    persona_name: Optional[str] = None
    attempt_index: Optional[int] = None
    status: str
    reward: Optional[float] = None
    passed: Optional[bool] = None
    turns: int = 0
    metric_scores: Optional[Dict[str, Any]] = None
    error_message: Optional[str] = None
    tool_call_count: int = 0
    tool_error_count: int = 0
    tool_expectations_met: Optional[bool] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class SimulationTrialDetailResponse(SimulationTrialResponse):
    speaker_segments: Optional[List[Dict[str, Any]]] = None
    call_analysis: Optional[Dict[str, Any]] = None
    trajectory: Optional[Dict[str, Any]] = None
    tool_calls: Optional[List[Dict[str, Any]]] = None
    tool_evaluation: Optional[Dict[str, Any]] = None
    llms: Optional[Dict[str, Any]] = None


class SimulationArtifactsResponse(BaseModel):
    url: str


class SimulationFailureAnalysisRequest(BaseModel):
    """Body for ``POST /simulation-runs/{run_ref}/failure-analysis``."""

    provider: Optional[str] = None
    model: Optional[str] = None
    credential_id: Optional[UUID] = None
    max_llm_calls: Optional[int] = Field(default=None, ge=20, le=500)


class SimulationFailureAnalysisResponse(BaseModel):
    """Failure clusters of trials that missed their success rules, plus prompt suggestions."""

    failed_trials: int = 0
    success_rules: Dict[str, str] = Field(
        default_factory=dict, description="metric_id -> human-readable success rule"
    )
    metric_clusters: Optional[EvaluationMetricClustersState] = None
    prompt_improvements: Optional[EvaluationPromptImprovementsState] = None


class SimulationComposedPromptResponse(BaseModel):
    agent_id: UUID
    agent_name: Optional[str] = None
    base_prompt: str
    composed_prompt: str
    accepted_count: int = 0


class SimulationRunPdfReportSections(BaseModel):
    run_summary: bool = True
    failure_diagnostics: bool = True
    prompt_improvements: bool = True
    methodology: bool = True


class SimulationRunPdfReportRequest(BaseModel):
    sections: SimulationRunPdfReportSections = Field(
        default_factory=SimulationRunPdfReportSections
    )
    platform_base_url: Optional[str] = None


# Tool connections (MCP servers, HTTP tools, Postgres) for production agents

ToolConnectionType = Literal["mcp", "http", "postgres"]
ToolSimulationMode = Literal["live", "mock_writes", "mock_all"]


class ToolConnectionCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    connection_type: ToolConnectionType
    preset: Optional[str] = Field(None, max_length=64)
    config: Dict[str, Any] = Field(default_factory=dict)
    # Write-only: {"headers": {...}, "env": {...}} or {"dsn": "..."}; never returned.
    secrets: Optional[Dict[str, Any]] = None
    simulation_mode: ToolSimulationMode = "mock_writes"


class ToolConnectionUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    config: Optional[Dict[str, Any]] = None
    # Merged into stored secrets; an empty string removes a key.
    secrets: Optional[Dict[str, Any]] = None
    simulation_mode: Optional[ToolSimulationMode] = None


class ToolConnectionTool(BaseModel):
    name: str
    exposed_name: str
    description: Optional[str] = None
    side_effect: Literal["read", "write"]
    input_schema: Optional[Dict[str, Any]] = None


class ToolConnectionResponse(BaseModel):
    id: UUID
    name: str
    slug: str
    connection_type: str
    preset: Optional[str] = None
    config: Dict[str, Any] = Field(default_factory=dict)
    simulation_mode: str
    secret_keys: List[str] = Field(default_factory=list)
    tools: List[ToolConnectionTool] = Field(default_factory=list)
    last_tested_at: Optional[datetime] = None
    last_error: Optional[str] = None
    agent_count: int = 0
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class AgentToolConnectionLink(BaseModel):
    tool_connection_id: UUID
    # Raw tool names from the connection; null = every tool.
    enabled_tools: Optional[List[str]] = None


class AgentToolConnectionsUpdate(BaseModel):
    links: List[AgentToolConnectionLink] = Field(default_factory=list)


class AgentToolCatalogEntry(BaseModel):
    name: str
    description: Optional[str] = None
    source: str
    side_effect: Literal["read", "write"]
    simulation_behavior: Literal["live", "mocked"]
