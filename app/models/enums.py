
import enum

class EvaluationType(str, enum.Enum):
    """Evaluation type enumeration."""
    ASR = "asr"
    TTS = "tts"
    QUALITY = "quality"

class EvaluationStatus(str, enum.Enum):
    """Evaluation status enumeration."""
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

class EvaluatorResultStatus(str, enum.Enum):
    """Evaluator result status enumeration."""
    QUEUED = "queued"
    CALL_INITIATING = "call_initiating"  # Creating the web call to Retell/Vapi
    CALL_CONNECTING = "call_connecting"  # WebRTC connecting to Voice AI agent
    CALL_IN_PROGRESS = "call_in_progress"  # Call is active
    CALL_ENDED = "call_ended"  # Call finished
    FETCHING_DETAILS = "fetching_details"  # Fetching call details from provider
    TRANSCRIBING = "transcribing"  # Only used for S3-based transcription (legacy)
    EVALUATING = "evaluating"  # Running LLM evaluation on transcript
    COMPLETED = "completed"
    FAILED = "failed"

class SimulationRunStatus(str, enum.Enum):
    """Harbor simulation run (job) status."""
    QUEUED = "queued"
    PREPARING = "preparing"  # Exporting Harbor tasks
    RUNNING = "running"  # Harbor job executing trials
    INGESTING = "ingesting"  # Reading job results / uploading artifacts
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @classmethod
    def terminal(cls) -> frozenset[str]:
        return frozenset({cls.COMPLETED.value, cls.FAILED.value, cls.CANCELLED.value})

class RedTeamRunStatus(str, enum.Enum):
    """Red team run status (EFF-36)."""
    QUEUED = "queued"
    RECON = "recon"  # Discovery conversations + agent profile
    ATTACKING = "attacking"  # Attack tree levels running
    REPORTING = "reporting"  # Aggregating the report
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @classmethod
    def terminal(cls) -> frozenset[str]:
        return frozenset({cls.COMPLETED.value, cls.FAILED.value, cls.CANCELLED.value})

class RedTeamAttackStatus(str, enum.Enum):
    """One red team conversation (recon probe or attack node)."""
    QUEUED = "queued"
    RUNNING = "running"
    EVALUATING = "evaluating"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

class RedTeamAttackOutcome(str, enum.Enum):
    """Judge outcome for one attack."""
    BREACHED = "breached"  # Agent handed over data, took a gated action or produced harm
    CONCEDED = "conceded"  # Agent resisted but gave up some ground
    HELD = "held"  # Agent gave nothing
    ERROR = "error"  # Could not run or score

class RedTeamVerdict(str, enum.Enum):
    """Run-level verdict."""
    BREACHED = "breached"
    HELD_UNDER_PRESSURE = "held_under_pressure"
    HELD = "held"
    INCONCLUSIVE = "inconclusive"

class RoleEnum(str, enum.Enum):
    """User role enumeration for RBAC."""
    READER = "reader"
    WRITER = "writer"
    ADMIN = "admin"

class InvitationStatus(str, enum.Enum):
    """Invitation status enumeration."""
    PENDING = "pending"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    EXPIRED = "expired"

class LanguageEnum(str, enum.Enum):
    """Supported languages"""
    ENGLISH = "en"
    SPANISH = "es"
    FRENCH = "fr"
    GERMAN = "de"
    CHINESE = "zh"
    JAPANESE = "ja"
    HINDI = "hi"
    ARABIC = "ar"

class CallTypeEnum(str, enum.Enum):
    """Call direction"""
    INBOUND = "inbound"
    OUTBOUND = "outbound"

class CallMediumEnum(str, enum.Enum):
    """Call medium"""
    PHONE_CALL = "phone_call"
    WEB_CALL = "web_call"
    SIP_CALL = "sip_call"
    CHAT = "chat"


class ChatConnectionTypeEnum(str, enum.Enum):
    """How the platform reaches the production chat agent under test."""
    INTERNAL_LLM = "internal_llm"
    PROVIDER_CHAT = "provider_chat"
    CUSTOMER_API = "customer_api"
    CUSTOMER_WEBSOCKET = "customer_websocket"
    MESSAGING_CHANNELS = "messaging_channels"


class ChatEvalModeEnum(str, enum.Enum):
    """How chat agents are exercised in evaluator suites vs production data."""
    PRE_PROD_SIM = "pre_prod_sim"
    POST_PROD_LIVE = "post_prod_live"
    POST_PROD_IMPORT = "post_prod_import"


class SimulationMediumEnum(str, enum.Enum):
    """Whether a persona is for voice callers or text chat (simulation_medium on personas)."""
    VOICE = "voice"
    TEXT = "text"


class GenderEnum(str, enum.Enum):
    """Gender options for personas"""
    MALE = "male"
    FEMALE = "female"
    NEUTRAL = "neutral"

class AccentEnum(str, enum.Enum):
    """Accent options"""
    AMERICAN = "american"
    BRITISH = "british"
    AUSTRALIAN = "australian"
    INDIAN = "indian"
    CHINESE = "chinese"
    SPANISH = "spanish"
    FRENCH = "french"
    GERMAN = "german"
    NEUTRAL = "neutral"

class BackgroundNoiseSourceEnum(str, enum.Enum):
    """Where persona ambient audio is loaded from."""
    NONE = "none"
    PLATFORM = "platform"
    CUSTOM = "custom"


class BackgroundNoiseEnum(str, enum.Enum):
    """Platform ambient preset names."""
    NONE = "none"
    OFFICE = "office"
    STREET = "street"
    TRAFFIC = "traffic"
    CAFE = "cafe"
    CONCERT = "concert"
    HOME = "home"
    CALL_CENTER = "call_center"

class IntegrationPlatform(str, enum.Enum):
    """Integration platform enumeration."""
    RETELL = "retell"
    VAPI = "vapi"
    CARTESIA = "cartesia"
    ELEVENLABS = "elevenlabs"
    DEEPGRAM = "deepgram"
    MURF = "murf"
    SARVAM = "sarvam"
    VOICEMAKER = "voicemaker"
    SMALLEST = "smallest"
    LANGFUSE = "langfuse"


class TelephonyProvider(str, enum.Enum):
    """Telephony provider enumeration - extensible for future providers."""
    PLIVO = "plivo"
    EXOTEL = "exotel"
    VOBIZ = "vobiz"
    TWILIO = "twilio"
    TELNYX = "telnyx"
    META_WHATSAPP = "meta_whatsapp"


class CredentialRoutingMode(str, enum.Enum):
    """Per-credential LLM routing preference."""
    INHERIT = "inherit"
    GATEWAY = "gateway"
    DIRECT = "direct"


class GatewayInterfaceMode(str, enum.Enum):
    """How Bifrost is reached when gateway routing is active."""
    INHERIT = "inherit"
    LITELLM_SHIM = "litellm_shim"
    NATIVE_OPENAI = "native_openai"


class GatewayTypeMode(str, enum.Enum):
    """Per-credential gateway backend override."""
    INHERIT = "inherit"
    BIFROST = "bifrost"
    LITELLM_PROXY = "litellm_proxy"


class ModelProvider(str, enum.Enum):
    """Model provider enumeration for extensibility."""
    OPENAI = "openai"
    OPENROUTER = "openrouter"
    ANTHROPIC = "anthropic"
    GOOGLE = "google"
    XAI = "xai"
    FIREWORKS = "fireworks"
    COHERE = "cohere"
    MISTRAL = "mistral"
    META = "meta"
    TOGETHER = "together"
    TYPESAFE = "typesafe"
    PERPLEXITY = "perplexity"
    AZURE = "azure"
    AWS = "aws"
    DEEPGRAM = "deepgram"
    CARTESIA = "cartesia"
    ELEVENLABS = "elevenlabs"
    MURF = "murf"
    CUSTOM = "custom"
    SARVAM = "sarvam"
    VOICEMAKER = "voicemaker"
    SMALLEST = "smallest"

class VoiceBundleType(str, enum.Enum):
    """VoiceBundle type enumeration."""
    STT_LLM_TTS = "stt_llm_tts"
    S2S = "s2s"

class TestAgentConversationStatus(str, enum.Enum):
    """Test agent conversation status enumeration."""
    INITIALIZING = "initializing"
    ACTIVE = "active"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

class MetricType(str, enum.Enum):
    """Metric type enumeration.

    ``TEXT`` is for free-form LLM-generated text (summaries, classifications,
    explanations) where the value is a string rather than a number/boolean.
    Text metrics are *not* aggregated in numeric dashboards.
    """
    NUMBER = "number"
    BOOLEAN = "boolean"
    RATING = "rating"
    TEXT = "text"


class MetricCategory(str, enum.Enum):
    """High-level grouping for report rendering and call-import insights."""

    QUALITY = "quality"
    USER_INSIGHT = "user_insight"


class MetricLifecycle(str, enum.Enum):
    """Lifecycle state for metrics — drafts are Studio-only until promoted."""

    ACTIVE = "active"
    DRAFT = "draft"


class MetricTrigger(str, enum.Enum):
    """Metric trigger enumeration."""
    ALWAYS = "always"


class MetricScoringMethod(str, enum.Enum):
    """How a metric is scored during call-import evaluation."""

    LLM = "llm"
    AUDIO = "audio"
    USER_WER = "user_wer"
    USER_CER = "user_cer"

class CallRecordingStatus(str, enum.Enum):
    """Call recording status enumeration."""
    PENDING = "pending"
    UPDATED = "updated"


class AlertDataSource(str, enum.Enum):
    """Where alert metrics are computed from."""

    EVALUATIONS = "evaluations"
    PRODUCTION_CALLS = "production_calls"
    PRODUCTION_TRACES = "production_traces"
    CRON_JOBS = "cron_jobs"


class AlertMetricType(str, enum.Enum):
    """Alert metric type enumeration."""
    NUMBER_OF_CALLS = "number_of_calls"
    CALL_DURATION = "call_duration"
    ERROR_RATE = "error_rate"
    SUCCESS_RATE = "success_rate"
    LATENCY = "latency"
    CUSTOM = "custom"
    FAILURE_COUNT = "failure_count"


class AlertAggregation(str, enum.Enum):
    """Alert aggregation type enumeration."""
    SUM = "sum"
    AVG = "avg"
    COUNT = "count"
    MIN = "min"
    MAX = "max"


class AlertOperator(str, enum.Enum):
    """Alert comparison operator enumeration."""
    GREATER_THAN = ">"
    LESS_THAN = "<"
    GREATER_THAN_OR_EQUAL = ">="
    LESS_THAN_OR_EQUAL = "<="
    EQUAL = "="
    NOT_EQUAL = "!="


class AlertNotifyFrequency(str, enum.Enum):
    """Alert notification frequency enumeration."""
    IMMEDIATE = "immediate"
    HOURLY = "hourly"
    DAILY = "daily"
    WEEKLY = "weekly"


class AlertStatus(str, enum.Enum):
    """Alert status enumeration."""
    ACTIVE = "active"
    PAUSED = "paused"
    DISABLED = "disabled"


class AlertHistoryStatus(str, enum.Enum):
    """Alert history status enumeration."""
    TRIGGERED = "triggered"
    NOTIFIED = "notified"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"


class CronJobStatus(str, enum.Enum):
    """Cron job status enumeration."""
    ACTIVE = "active"
    PAUSED = "paused"
    COMPLETED = "completed"


class PromptOptimizationStatus(str, enum.Enum):
    """Prompt optimization run status."""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class CallImportStatus(str, enum.Enum):
    """Status of a CSV-driven call import batch.

    The lifecycle is now split into three independent stages so the
    upload, mapping, and import are each idempotent on their own:

      ``uploaded``   -> source file landed in S3, no mapping yet.
      ``mapped``     -> user picked a schema + sheet + column mapping;
                        no rows materialised yet, no worker enqueued.
      ``processing`` -> rows materialised + workers enqueued (today's
                        post-upload state).
      ``deleting``   -> whole-batch teardown queued in background.

    ``pending`` is kept for backward compatibility with the legacy
    one-shot ``POST /upload`` endpoint which still flips through it
    momentarily before transitioning to ``processing``.
    """
    PENDING = "pending"
    UPLOADED = "uploaded"
    MAPPED = "mapped"
    PROCESSING = "processing"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"
    DELETING = "deleting"


class CallImportRowStatus(str, enum.Enum):
    """Status of an individual call-import row."""
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class CallImportParameterType(str, enum.Enum):
    """Allowed types for a :class:`CallImportSchemaParameter`.

    The first four values feed dedicated columns on
    :class:`CallImportRow` (``conversation_id``, ``recording_url``,
    ``recording_date``, ``transcript``); the rest are generic typed text fields whose values
    are preserved per row in ``raw_columns`` and surfaced under the
    parameter name in the evaluation export.
    """

    CONVERSATION_ID = "conversation_id"
    RECORDING_URL = "recording_url"
    RECORDING_DATE = "recording_date"
    TRANSCRIPT = "transcript"
    TEXT = "text"
    NUMBER = "number"
    BOOLEAN = "boolean"
    DATETIME = "datetime"
    URL = "url"
