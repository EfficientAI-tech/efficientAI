// API Types matching the backend schemas

export type { LLMGenerationConfig } from '../config/llmGenerationParams'
import type { LLMGenerationConfig } from '../config/llmGenerationParams'

export enum EvaluationType {
  ASR = 'asr',
  TTS = 'tts',
}

export enum EvaluationStatus {
  PENDING = 'pending',
  PROCESSING = 'processing',
  COMPLETED = 'completed',
  FAILED = 'failed',
  CANCELLED = 'cancelled',
}

export interface AudioFile {
  id: string
  filename: string
  format: string
  file_size: number
  duration?: number | null
  sample_rate?: number | null
  channels?: number | null
  uploaded_at: string
}

export interface Evaluation {
  id: string
  audio_id: string
  reference_text?: string | null
  evaluation_type: EvaluationType
  model_name?: string | null
  status: EvaluationStatus
  metrics_requested?: string[] | null
  created_at: string
  started_at?: string | null
  completed_at?: string | null
  error_message?: string | null
}

export interface DashboardSummary {
  evaluations: {
    total: number
    completed: number
    pending: number
    failed: number
  }
  resources: {
    agents: number
    personas: number
    scenarios: number
    integrations: number
    voice_bundles: number
  }
  setup_progress: {
    has_integration: boolean
    has_voice_bundle: boolean
    has_agent: boolean
    has_evaluation: boolean
  }
  metrics: {
    total: number
    enabled: number
  }
  call_imports: {
    total: number
  }
  call_import_evaluations: {
    total: number
    completed: number
    running: number
    failed: number
  }
  recent_evaluations: Evaluation[]
}

export interface ModelConfigEntry {
  provider: string
  model_type: string
  description?: string
  featured?: boolean
  featured_rank?: number
  highlights?: string[]
}

export interface EvaluationCreate {
  audio_id: string
  reference_text?: string | null
  evaluation_type: EvaluationType
  model_name?: string | null
  metrics?: string[]
}

export interface EvaluationResult {
  evaluation_id: string
  status: EvaluationStatus
  transcript?: string | null
  metrics: Record<string, any>
  processing_time?: number | null
  model_used?: string | null
  created_at: string
}

export interface BatchEvaluationResult {
  processed_files: number
  failed_files: number
  aggregated_metrics?: Record<string, any> | null
  individual_results: EvaluationResult[]
}

/** Voice agent evaluator run (evaluator_results table). */
export type EvaluatorResultStatus =
  | 'queued'
  | 'call_initiating'
  | 'call_connecting'
  | 'call_in_progress'
  | 'call_ended'
  | 'transcribing'
  | 'evaluating'
  | 'fetching_details'
  | 'completed'
  | 'failed'

export interface EvaluatorResultMetricScore {
  value: unknown
  type: string
  metric_name: string
  parent_metric_id?: string | null
  passed?: boolean | null
}

export interface EvaluatorResultRow {
  id: string
  result_id: string
  name: string | null
  evaluator_id: string | null
  agent_id?: string | null
  persona_id?: string | null
  scenario_id?: string | null
  suite_id?: string | null
  timestamp: string
  duration_seconds: number | null
  status: EvaluatorResultStatus
  metric_scores: Record<string, EvaluatorResultMetricScore> | null
  error_message: string | null
  provider_platform?: string | null
  call_data?: Record<string, unknown> | null
  agent?: { id: string; name: string; call_medium?: string | null } | null
  persona?: { id: string; name: string } | null
  scenario?: { id: string; name: string } | null
}

export interface EvaluatorResultListResponse {
  items: EvaluatorResultRow[]
  total: number
  usage_cost_usd?: number | null
}

export interface EvaluatorResultCounts {
  total: number
  completed: number
  failed: number
  in_progress: number
  last_run_at?: string | null
}

export interface EvaluatorResultsScenarioSummary {
  scenario_id: string
  scenario_name: string
  counts: EvaluatorResultCounts
}

export interface EvaluatorResultsSuiteSummary {
  suite_id: string
  suite_name?: string | null
  agent_id: string
  persona_id?: string | null
  counts: EvaluatorResultCounts
  scenarios?: EvaluatorResultsScenarioSummary[] | null
}

export interface EvaluatorResultsAgentSummary {
  agent_id: string
  agent_name: string
  counts: EvaluatorResultCounts
  suites?: EvaluatorResultsSuiteSummary[] | null
}

export interface EvaluatorResultsOverviewResponse {
  workspace_counts: EvaluatorResultCounts
  agents: EvaluatorResultsAgentSummary[]
  unassigned: {
    counts: EvaluatorResultCounts
    recent_result_ids: string[]
  }
}

export interface ListEvaluatorResultsParams {
  skip?: number
  limit?: number
  evaluatorId?: string
  agentId?: string
  suiteId?: string
  scenarioId?: string
  status?: 'completed' | 'failed' | 'in_progress'
  since?: string
  until?: string
  unassignedOnly?: boolean
  playground?: boolean
  testAgentsOnly?: boolean
  metricId?: string
  usageModel?: string
  toolUse?: string
  toolProduct?: string
  toolFailuresOnly?: boolean
  hasToolCalls?: boolean
}

export interface APIKey {
  id: string
  key: string
  name?: string | null
  is_active: boolean
  created_at: string
  last_used?: string | null
  message?: string
}

export interface MessageResponse {
  message: string
}

export interface InvitationAcceptResponse {
  message: string
  join_notice?: string | null
}

// IAM & User Types
export enum Role {
  READER = 'reader',
  WRITER = 'writer',
  ADMIN = 'admin',
}

export enum InvitationStatus {
  PENDING = 'pending',
  ACCEPTED = 'accepted',
  DECLINED = 'declined',
  EXPIRED = 'expired',
}

export interface User {
  id: string
  email: string
  name?: string | null
  is_active: boolean
  created_at: string
}

export interface OrganizationMember {
  id: string
  user_id: string
  organization_id: string
  role: Role
  joined_at: string
  user: User
}

export interface Invitation {
  id: string
  organization_id: string
  email: string
  role: Role
  status: InvitationStatus
  expires_at: string
  created_at: string
  organization_name?: string | null
  workspace_ids?: string[]
  workspace_names?: string[]
  invite_path?: string | null
  invite_url?: string | null
}

export interface InvitationPreview {
  organization_name?: string | null
  email: string
  role: string
  expires_at: string
  status: string
  user_exists: boolean
  has_password: boolean
  workspace_ids?: string[]
  workspace_names?: string[]
}

export interface InvitationCreate {
  email: string
  role: Role
  workspace_ids: string[]
}

export interface RoleUpdate {
  role: Role
}

export interface Profile {
  id: string
  email: string
  name?: string | null
  first_name?: string | null
  last_name?: string | null
  created_at: string
  organizations: Array<{
    id: string
    name: string
    role: string
    joined_at: string
  }>
}

export interface UserUpdate {
  name?: string | null
  first_name?: string | null
  last_name?: string | null
  email?: string | null
}

export interface UserPreferences {
  theme?: string
  notifications_enabled?: boolean
  email_notifications?: boolean
  default_language?: string
  [key: string]: any
}

export interface UserPreferencesUpdate {
  theme?: string
  notifications_enabled?: boolean
  email_notifications?: boolean
  default_language?: string
  [key: string]: any
}

// Integration Types
export enum IntegrationPlatform {
  RETELL = 'retell',
  VAPI = 'vapi',
  CARTESIA = 'cartesia',
  ELEVENLABS = 'elevenlabs',
  DEEPGRAM = 'deepgram',
  MURF = 'murf',
  SARVAM = 'sarvam',
  VOICEMAKER = 'voicemaker',
  SMALLEST = 'smallest',
  LANGFUSE = 'langfuse',
}

export enum TelephonyProvider {
  PLIVO = 'plivo',
  EXOTEL = 'exotel',
  VOBIZ = 'vobiz',
  TWILIO = 'twilio',
  TELNYX = 'telnyx',
  META_WHATSAPP = 'meta_whatsapp',
}

export type CredentialRoutingMode = 'inherit' | 'gateway' | 'direct'
export type GatewayInterfaceMode = 'inherit' | 'litellm_shim' | 'native_openai'
/** Per-credential gateway backend override. */
export type CredentialGatewayType = 'inherit' | 'bifrost' | 'litellm_proxy'

export type EffectiveCredentialRouting =
  | 'inherit'
  | 'direct'
  | 'gateway'
  | 'bifrost'
  | 'litellm_proxy'

export interface Integration {
  id: string
  organization_id: string
  platform: IntegrationPlatform
  name?: string | null
  public_key?: string | null
  api_base_url?: string | null
  is_active: boolean
  /** True if this row is the default credential for (org, platform). */
  is_default?: boolean
  routing_mode?: CredentialRoutingMode
  effective_routing?: EffectiveCredentialRouting
  created_at: string
  updated_at: string
  last_tested_at?: string | null
  settings?: Record<string, unknown> | null
}

export interface IntegrationCreate {
  platform: IntegrationPlatform
  api_key: string
  public_key?: string
  api_base_url?: string | null
  name?: string | null
  routing_mode?: CredentialRoutingMode
  /** Mark the new credential as the default for (org, platform). */
  is_default?: boolean
  settings?: Record<string, unknown> | null
}

export interface IntegrationVoiceAgentListItem {
  id: string
  name: string
}

export interface ListIntegrationVoiceAgentsResponse {
  agents: IntegrationVoiceAgentListItem[]
  platform: string
  cached: boolean
  truncated: boolean
  list_supported: boolean
  message?: string | null
}

// VoiceBundle Types
export enum ModelProvider {
  OPENAI = 'openai',
  OPENROUTER = 'openrouter',
  ANTHROPIC = 'anthropic',
  GOOGLE = 'google',
  XAI = 'xai',
  FIREWORKS = 'fireworks',
  COHERE = 'cohere',
  MISTRAL = 'mistral',
  META = 'meta',
  TOGETHER = 'together',
  TYPESAFE = 'typesafe',
  PERPLEXITY = 'perplexity',
  AZURE = 'azure',
  AWS = 'aws',
  DEEPGRAM = 'deepgram',
  CARTESIA = 'cartesia',
  ELEVENLABS = 'elevenlabs',
  MURF = 'murf',
  CUSTOM = 'custom',
  SARVAM = 'sarvam',
  VOICEMAKER = 'voicemaker',
  SMALLEST = 'smallest',
}

// AI Provider Types
export interface AIProvider {
  id: string
  provider: ModelProvider
  api_key?: string | null
  name?: string | null
  endpoint_url?: string | null
  is_active: boolean
  /** True if this row is the default credential for (org, provider). */
  is_default?: boolean
  routing_mode?: CredentialRoutingMode
  gateway_model?: string | null
  gateway_type?: CredentialGatewayType
  gateway_interface?: GatewayInterfaceMode
  gateway_base_url?: string | null
  gateway_auth_header?: string | null
  gateway_auth_secret_env?: string | null
  has_gateway_auth_secret?: boolean
  gateway_extra_headers?: Record<string, string> | null
  enabled_models?: string[] | null
  /** True when provider secrets are resolved by the Bifrost gateway. */
  gateway_managed?: boolean
  effective_routing?: EffectiveCredentialRouting
  effective_gateway_interface?: 'litellm_shim' | 'native_openai'
  effective_gateway_type?: 'bifrost' | 'litellm_proxy'
  created_at: string
  updated_at: string
  last_tested_at?: string | null
}

export interface AIProviderCreate {
  provider: ModelProvider
  api_key?: string | null
  name?: string | null
  endpoint_url?: string | null
  routing_mode?: CredentialRoutingMode
  gateway_model?: string | null
  gateway_type?: CredentialGatewayType
  gateway_interface?: GatewayInterfaceMode
  gateway_base_url?: string | null
  gateway_auth_header?: string | null
  gateway_auth_secret_env?: string | null
  gateway_auth_secret?: string | null
  gateway_extra_headers?: Record<string, string> | null
  enabled_models?: string[] | null
  /** Mark the new credential as the default for (org, provider). */
  is_default?: boolean
}

export interface AIProviderUpdate {
  api_key?: string | null
  name?: string | null
  endpoint_url?: string | null
  is_active?: boolean
  routing_mode?: CredentialRoutingMode
  gateway_model?: string | null
  gateway_type?: CredentialGatewayType
  gateway_interface?: GatewayInterfaceMode
  gateway_base_url?: string | null
  gateway_auth_header?: string | null
  gateway_auth_secret_env?: string | null
  gateway_auth_secret?: string | null
  clear_gateway_auth_secret?: boolean
  gateway_extra_headers?: Record<string, string> | null
  enabled_models?: string[] | null
}

export enum VoiceBundleType {
  STT_LLM_TTS = 'stt_llm_tts',
  S2S = 's2s',
}

export interface VoiceBundle {
  id: string
  name: string
  description?: string | null
  bundle_type: VoiceBundleType
  stt_provider?: ModelProvider | null
  stt_model?: string | null
  /**
   * Optional explicit AIProvider/Integration row id for STT. When null the
   * runtime resolver picks the default credential for stt_provider.
   */
  stt_credential_id?: string | null
  llm_provider?: ModelProvider | null
  llm_model?: string | null
  llm_temperature?: number | null
  llm_max_tokens?: number | null
  llm_config?: Record<string, any> | null
  llm_credential_id?: string | null
  tts_provider?: ModelProvider | null
  tts_model?: string | null
  tts_voice?: string | null
  tts_config?: Record<string, any> | null
  tts_credential_id?: string | null
  s2s_provider?: ModelProvider | null
  s2s_model?: string | null
  s2s_config?: Record<string, any> | null
  s2s_credential_id?: string | null
  extra_metadata?: Record<string, any> | null
  is_active: boolean
  created_at: string
  updated_at: string
  created_by?: string | null
}

export interface VoiceBundleCreate {
  name: string
  description?: string | null
  bundle_type?: VoiceBundleType
  stt_provider?: ModelProvider | null
  stt_model?: string | null
  stt_credential_id?: string | null
  llm_provider?: ModelProvider | null
  llm_model?: string | null
  llm_temperature?: number | null
  llm_max_tokens?: number | null
  llm_config?: Record<string, any> | null
  llm_credential_id?: string | null
  tts_provider?: ModelProvider | null
  tts_model?: string | null
  tts_voice?: string | null
  tts_config?: Record<string, any> | null
  tts_credential_id?: string | null
  s2s_provider?: ModelProvider | null
  s2s_model?: string | null
  s2s_config?: Record<string, any> | null
  s2s_credential_id?: string | null
  extra_metadata?: Record<string, any> | null
}

// Test Agent Types
export interface AgentPhoneAssignmentConflict {
  agent_id: string
  agent_name: string
  phone_number: string
}

export interface AgentPhoneAssignmentCheckResponse {
  available: boolean
  phone_number?: string | null
  conflict?: AgentPhoneAssignmentConflict | null
}

export interface TestAgentFirstMessage {
  production_mode: string
  production_message?: string | null
  caller_mode: string
  caller_message?: string | null
}

export interface TestAgentTemplate {
  sections: Array<{ key: string; title: string; content: string }>
  first_message: TestAgentFirstMessage
}

export interface TestAgent {
  id: string
  agent_id?: string | null
  name: string
  phone_number?: string | null
  telephony_phone_number_id?: string | null
  language: string
  description: string | null
  test_agent_template?: TestAgentTemplate | null
  prompt_variables?: Record<string, string> | null
  silence_hangup_secs?: number
  call_type: string
  call_medium: string
  voice_bundle_id?: string | null
  voice_ai_integration_id?: string | null
  voice_ai_agent_id?: string | null
  provider_prompt?: string | null
  provider_prompt_synced_at?: string | null
  chat_connection_type?: string | null
  main_llm_provider?: string | null
  main_llm_model?: string | null
  main_llm_credential_id?: string | null
  test_llm_provider?: string | null
  test_llm_model?: string | null
  test_llm_credential_id?: string | null
  chat_connection_config?: Record<string, unknown> | null
  chat_eval_mode?: string | null
  /** Production agent's knowledge bases. */
  knowledge_base_ids?: string[]
  /** True when the signed-in user starred this agent. Other people do not see it. */
  is_favorite?: boolean
  /** Test agent's (simulated customer's) knowledge bases. */
  test_knowledge_base_ids?: string[]
  created_at: string
  updated_at: string
}

// Test Agent Conversation Types
export interface TestAgentConversation {
  id: string
  organization_id: string
  agent_id: string
  persona_id: string
  scenario_id: string
  voice_bundle_id: string
  status: string
  live_transcription?: Array<{
    speaker: string
    text: string
    timestamp: number
    audio_segment_key?: string
  }> | null
  conversation_audio_key?: string | null
  full_transcript?: string | null
  started_at: string
  ended_at?: string | null
  duration_seconds?: number | null
  conversation_metadata?: Record<string, any> | null
  created_at: string
  updated_at: string
  created_by?: string | null
}

export interface TestAgentConversationCreate {
  agent_id: string
  persona_id: string
  scenario_id: string
  voice_bundle_id: string
  conversation_metadata?: Record<string, any> | null
}

export interface TestAgentConversationUpdate {
  status?: string | null
  live_transcription?: Array<Record<string, any>> | null
  full_transcript?: string | null
  conversation_metadata?: Record<string, any> | null
}

export interface VoiceBundleUpdate {
  name?: string
  description?: string | null
  stt_provider?: ModelProvider
  stt_model?: string
  stt_credential_id?: string | null
  llm_provider?: ModelProvider
  llm_model?: string
  llm_temperature?: number | null
  llm_max_tokens?: number | null
  llm_config?: Record<string, any> | null
  llm_credential_id?: string | null
  tts_provider?: ModelProvider
  tts_model?: string
  tts_voice?: string | null
  tts_config?: Record<string, any> | null
  tts_credential_id?: string | null
  s2s_provider?: ModelProvider | null
  s2s_model?: string | null
  s2s_config?: Record<string, any> | null
  s2s_credential_id?: string | null
  extra_metadata?: Record<string, any> | null
  is_active?: boolean
}

// Data Sources Types
export interface S3ConnectionTest {
  bucket_name: string
  region?: string
  access_key_id: string
  secret_access_key: string
  endpoint_url?: string | null
}

export interface S3ConnectionTestResponse {
  success: boolean
  message: string
  bucket_name?: string | null
}

export interface S3FileInfo {
  key: string
  filename: string
  size: number
  last_modified: string
}

export interface S3FolderInfo {
  name: string
  path: string
}

export interface S3ListFilesResponse {
  files: S3FileInfo[]
  total: number
  prefix?: string | null
}

export interface S3BrowseResponse {
  folders: S3FolderInfo[]
  files: S3FileInfo[]
  current_path: string
  organization_id: string
}

export interface S3Status {
  enabled: boolean
  provider?: 's3' | 'gcs' | string
  error?: string | null
}

// Alert Types
export enum AlertMetricType {
  NUMBER_OF_CALLS = 'number_of_calls',
  CALL_DURATION = 'call_duration',
  ERROR_RATE = 'error_rate',
  SUCCESS_RATE = 'success_rate',
  LATENCY = 'latency',
  CUSTOM = 'custom',
}

export enum AlertAggregation {
  SUM = 'sum',
  AVG = 'avg',
  COUNT = 'count',
  MIN = 'min',
  MAX = 'max',
}

export enum AlertOperator {
  GREATER_THAN = '>',
  LESS_THAN = '<',
  GREATER_THAN_OR_EQUAL = '>=',
  LESS_THAN_OR_EQUAL = '<=',
  EQUAL = '=',
  NOT_EQUAL = '!=',
}

export enum AlertNotifyFrequency {
  IMMEDIATE = 'immediate',
  HOURLY = 'hourly',
  DAILY = 'daily',
  WEEKLY = 'weekly',
}

export enum AlertStatus {
  ACTIVE = 'active',
  PAUSED = 'paused',
  DISABLED = 'disabled',
}

export enum AlertDataSource {
  EVALUATIONS = 'evaluations',
  PRODUCTION_CALLS = 'production_calls',
  PRODUCTION_TRACES = 'production_traces',
}

export enum AlertHistoryStatus {
  TRIGGERED = 'triggered',
  NOTIFIED = 'notified',
  ACKNOWLEDGED = 'acknowledged',
  RESOLVED = 'resolved',
}

export interface Alert {
  id: string
  organization_id: string
  name: string
  description?: string | null
  data_source?: AlertDataSource | string
  metric_type: AlertMetricType
  aggregation: AlertAggregation
  operator: AlertOperator
  threshold_value: number
  time_window_minutes: number
  agent_ids?: string[] | null
  notify_frequency: AlertNotifyFrequency
  notify_emails?: string[] | null
  notify_webhooks?: string[] | null
  notify_pagerduty_routing_keys?: string[] | null
  status: AlertStatus
  created_at: string
  updated_at: string
  created_by?: string | null
}

export interface AlertCreate {
  name: string
  description?: string | null
  metric_type?: AlertMetricType
  aggregation?: AlertAggregation
  operator?: AlertOperator
  threshold_value: number
  time_window_minutes?: number
  agent_ids?: string[] | null
  notify_frequency?: AlertNotifyFrequency
  notify_emails?: string[]
  notify_webhooks?: string[]
}

export interface AlertUpdate {
  name?: string
  description?: string | null
  metric_type?: AlertMetricType
  aggregation?: AlertAggregation
  operator?: AlertOperator
  threshold_value?: number
  time_window_minutes?: number
  agent_ids?: string[] | null
  notify_frequency?: AlertNotifyFrequency
  notify_emails?: string[]
  notify_webhooks?: string[]
  status?: AlertStatus
}

export interface AlertHistoryItem {
  id: string
  organization_id: string
  alert_id: string
  triggered_at: string
  triggered_value: number
  threshold_value: number
  status: AlertHistoryStatus
  notified_at?: string | null
  notification_details?: Record<string, any> | null
  acknowledged_at?: string | null
  acknowledged_by?: string | null
  resolved_at?: string | null
  resolved_by?: string | null
  resolution_notes?: string | null
  context_data?: Record<string, any> | null
  created_at: string
  updated_at: string
  alert?: Alert
}


// Cron Job Types
export enum CronJobStatus {
  ACTIVE = 'active',
  PAUSED = 'paused',
  COMPLETED = 'completed',
}

export interface CronJob {
  id: string
  organization_id: string
  name: string
  cron_expression: string
  timezone: string
  max_runs: number
  current_runs: number
  evaluator_ids: string[]
  status: CronJobStatus
  next_run_at?: string | null
  last_run_at?: string | null
  created_at: string
  updated_at: string
  created_by?: string | null
}

export interface CronJobCreate {
  name: string
  cron_expression: string
  timezone: string
  max_runs: number
  evaluator_ids: string[]
}

export interface CronJobUpdate {
  name?: string
  cron_expression?: string
  timezone?: string
  max_runs?: number
  evaluator_ids?: string[]
  status?: CronJobStatus
}

// --- Call Imports ---

/**
 * Lifecycle for a call-import batch.
 *
 *  - ``uploaded``   : file landed in S3, no mapping yet.
 *  - ``mapped``     : user picked a schema + sheet + column mapping; no
 *                     rows materialised yet, no worker enqueued.
 *  - ``processing`` : rows materialised + workers enqueued.
 *  - ``pending``    : transient state used by the legacy one-shot
 *                     ``POST /upload`` endpoint just before transitioning
 *                     to ``processing``.
 */
export type CallImportStatus =
  | 'pending'
  | 'uploaded'
  | 'mapped'
  | 'processing'
  | 'completed'
  | 'partial'
  | 'failed'
  | 'deleting'

export type CallImportRowStatus =
  | 'pending'
  | 'processing'
  | 'completed'
  | 'failed'

/** Where the value in `transcript` came from. */
export type CallImportTranscriptSource =
  | 'csv'
  | 'transcribed'
  | 'edited'
  | null
/** Lifecycle status for the post-hoc transcription workflow itself. */
export type CallImportTranscriptStatus =
  | 'idle'
  | 'pending'
  | 'running'
  | 'completed'
  | 'failed'
  | null

/**
 * Which transcript an evaluation run scored against.
 *  - `production`: the CSV-supplied value on `CallImportRow.transcript`.
 *  - `diarised`: the worker-produced value on `CallImportRow.diarised_transcript`.
 */
export type CallImportEvaluationTranscriptSource = 'production' | 'diarised'

/**
 * One contiguous turn inside ``CallImportRow.diarised_segments``.
 *
 * The diarisation worker rewrites each pyannote ``Speaker N`` label
 * into ``agent`` / ``user`` (first speaker = agent heuristic). Anything
 * beyond two distinct speakers keeps a generic ``speaker_N`` label so
 * multi-party recordings still render every voice.
 */
export interface CallImportDiarisedSegment {
  speaker: string
  text: string
  start: number
  end: number
  /** Original pyannote label (``Speaker 1`` / ``Speaker 2`` / ...). */
  raw_speaker: string
}

export interface CallImportRow {
  id: string
  row_index: number
  /** Mandatory identifier per row. Renamed from ``external_call_id``. */
  conversation_id: string
  recording_url: string | null
  recording_date: string | null
  /** Production transcript ΓÇö the value supplied via the CSV upload. */
  transcript: string | null
  /** Provenance of the stored production transcript (csv = CSV upload, edited = manual edit). */
  transcript_source: CallImportTranscriptSource
  /** Legacy: provider recorded by the original transcription worker before the split. */
  transcript_provider: string | null
  transcript_model: string | null
  transcript_status: CallImportTranscriptStatus
  transcript_error: string | null
  transcribed_at: string | null
  /** Diarised transcript ΓÇö produced by the post-hoc diarisation worker. */
  diarised_transcript: string | null
  /** Provider used by the diarisation worker (e.g. "deepgram"). */
  diarised_transcript_provider: string | null
  diarised_transcript_model: string | null
  diarised_transcript_status: CallImportTranscriptStatus
  diarised_transcript_error: string | null
  diarised_at: string | null
  /**
   * Structured speaker turns produced by the diarisation worker. Each
   * entry is a single contiguous turn shaped as
   * `{ speaker: 'agent' | 'user' | 'speaker_N', text, start, end,
   *   raw_speaker }`. ``diarised_transcript`` is a rendered
   * `<speaker>: <text>` view of this list with
   * ``diarised_speaker_swap`` applied. ``null`` on legacy rows that
   * were diarised before structured turns were persisted (or when the
   * STT provider didn't surface segments).
   */
  diarised_segments: CallImportDiarisedSegment[] | null
  /**
   * When ``true`` the ``agent`` <-> ``user`` mapping inside
   * ``diarised_segments`` is inverted in the rendered transcript /
   * CSV export. The worker writes the canonical mapping using a
   * "first speaker is the agent" heuristic; reviewers can flip the
   * toggle from the row detail panel without re-running diarisation.
   */
  diarised_speaker_swap: boolean
  /**
   * LLM that turned the STT plain-text output into structured
   * ``diarised_segments``. NULL on legacy rows (pre-LLM-diariser).
   */
  diarised_llm_provider: string | null
  diarised_llm_model: string | null
  /**
   * Exact prompt the LLM diariser ran with. Useful for the modal to
   * pre-fill its textarea when the operator wants to iterate on a
   * previously-diarised row.
   */
  diarised_prompt: string | null
  /**
   * Diarisation pipeline that produced this row's turns.
   * - `stt_llm` (default) ΓÇö two-stage STT then LLM diariser.
   * - `llm_only` ΓÇö single-stage multimodal LLM (audio in).
   * Read-only; written by the worker on each diarisation.
   */
  transcribe_mode?: 'stt_llm' | 'llm_only'
  /**
   * Per-row preservation of the mapped source cells. Values land here
   * as whatever type the schema parameter coerced them to ΓÇö
   * strings (text / url / conversation_id / recording_url /
   * recording_date / transcript / datetime), numbers, booleans, or
   * ``null`` for blanks. Always
   * coerce with ``String(value)`` before string operations.
   */
  raw_columns: Record<string, string | number | boolean | null> | null
  status: CallImportRowStatus
  recording_s3_key: string | null
  recording_content_type: string | null
  recording_size_bytes: number | null
  error_message: string | null
  attempts: number
  created_at: string
  updated_at: string
}

export interface CallImportTag {
  id: string
  name: string
  color: string | null
  created_at: string
  updated_at: string
}

/**
 * Parameter type tag on a Call Import schema parameter.
 *
 *  - ``conversation_id``: mandatory identifier (one per schema).
 *  - ``recording_url``: optional; feeds ``CallImportRow.recording_url``.
 *  - ``recording_date``: date-only call recording date used for reports.
 *  - ``transcript``: feeds ``CallImportRow.transcript``.
 *  - ``text`` / ``number`` / ``boolean`` / ``datetime`` / ``url``:
 *    generic typed fields preserved per row in ``raw_columns`` and
 *    surfaced in the evaluation export under the parameter's name.
 */
export type CallImportSchemaParameterType =
  | 'conversation_id'
  | 'recording_url'
  | 'recording_date'
  | 'transcript'
  | 'text'
  | 'number'
  | 'boolean'
  | 'datetime'
  | 'url'

export interface CallImportSchemaParameter {
  id?: string
  name: string
  type: CallImportSchemaParameterType
  description: string | null
  is_required: boolean
  ordering?: number
}

export interface CallImportSchema {
  id: string
  organization_id: string
  workspace_id: string
  name: string
  description: string | null
  parameters: CallImportSchemaParameter[]
  /** How many CallImport batches reference this schema. */
  usage_count: number
  created_at: string
  updated_at: string
}

export interface CallImportSchemaListResponse {
  items: CallImportSchema[]
  total: number
}

export interface CallImportSchemaCreate {
  name: string
  description?: string | null
  parameters: Array<Omit<CallImportSchemaParameter, 'id' | 'ordering'>>
}

export interface CallImportSchemaUpdate {
  name?: string
  description?: string | null
  parameters?: Array<Omit<CallImportSchemaParameter, 'id' | 'ordering'>>
}

/**
 * In-org Workspace - the active workspace scopes call imports and
 * metrics in the UI. The org's Default workspace is auto-seeded by
 * migration 033 and cannot be deleted.
 */
export interface Workspace {
  id: string
  organization_id: string
  name: string
  slug: string
  is_default: boolean
  is_active: boolean
  created_at: string
  updated_at: string
  role_id?: string | null
  role_name?: string | null
  capabilities?: string[]
}

export interface WorkspaceRole {
  id: string
  organization_id: string
  name: string
  description?: string | null
  capabilities: string[]
  is_system: boolean
  created_at: string
  updated_at: string
}

export interface WorkspaceMember {
  id: string
  workspace_id: string
  user_id: string
  role_id: string
  role_name: string
  user_email: string
  user_name?: string | null
  added_by_user_id?: string | null
  created_at: string
}

export interface CapabilityInfo {
  key: string
  label: string
}

export interface CapabilityDomain {
  key: string
  label: string
  capabilities: CapabilityInfo[]
}

export interface WorkspaceRoleCreate {
  name: string
  description?: string | null
  capabilities: string[]
}

export interface WorkspaceRoleUpdate {
  name?: string
  description?: string | null
  capabilities?: string[]
}

export interface CallImportSourceRowSkip {
  source_row: number
  reason: string
  message: string
}

/** UX phase of a provider batch evaluation run that is still in flight. */
export type BatchRunPhase =
  | 'preparing'
  | 'submitting'
  | 'at_provider'
  | 'writing_scores'

export interface CallImport {
  id: string
  organization_id: string
  /** Workspace this import belongs to. */
  workspace_id: string
  /**
   * Telephony provider key. ``null`` until the IMPORT stage in the
   * staged flow (which is the first step that knows the provider).
   * Always populated on post-import batches and on legacy one-shot
   * uploads.
   */
  provider: string | null
  telephony_integration_id: string | null
  original_filename: string | null
  /**
   * For Excel uploads, which worksheet this batch came from. ``null``
   * for CSV uploads (CSV files have no sheet concept) and for any
   * imports created before multi-sheet support landed.
   */
  sheet_name: string | null
  /** Optional free-text dataset label (high-level segregation filter). */
  dataset: string | null
  /** `chat` for transcript-only post-prod chat batches; null or voice otherwise. */
  content_modality?: string | null
  /** Tags currently attached to this import. Empty array if untagged. */
  tags: CallImportTag[]
  /**
   * Reusable Input Parameter schema the batch was uploaded against.
   * NULL on legacy batches uploaded before the schema-driven flow shipped.
   */
  schema_id: string | null
  /**
   * Schema-driven mapping: ``{parameter_name: csv_header}``. Empty on
   * legacy batches; check ``column_mapping`` / ``extra_columns`` /
   * ``custom_column_mapping`` instead for those.
   */
  parameter_mapping: Record<string, string>
  /** Legacy free-form mapping kept for batches uploaded before schemas. */
  column_mapping: Record<string, string | null>
  /** Legacy extra-column list kept for backwards-compat. */
  extra_columns: string[]
  /** Legacy uploader-named columns kept for backwards-compat. */
  custom_column_mapping: Record<string, string>
  /**
   * Source headers the uploader explicitly skipped, captured at the
   * MAP stage. Empty for legacy one-shot uploads where the value was
   * ephemeral.
   */
  skipped_columns: string[]
  /**
   * Source rows skipped at parse time (missing/invalid required fields, URLs, etc.).
   */
  source_row_skips?: CallImportSourceRowSkip[]
  /** S3 key for the staged source file. ``null`` on legacy batches. */
  source_s3_key: string | null
  /** ``'csv'`` / ``'xlsx'`` for staged files, or ``'audio'`` for manual uploads. */
  source_format: string | null
  source_size_bytes: number | null
  source_content_type: string | null
  /**
   * Snapshot of the file's sheets + headers captured at UPLOAD time so
   * the MAP UI can render without re-fetching the source from S3.
   * ``null`` on legacy batches.
   */
  available_sheets: CallImportPreviewSheet[] | null
  total_rows: number
  completed_rows: number
  failed_rows: number
  /** Import rows whose download/fetch status is currently processing. */
  import_rows_processing?: number
  status: CallImportStatus
  error_message: string | null
  /** Status of the most recent evaluation run, when any evaluation exists. */
  latest_evaluation_status?: string | null
  latest_evaluation_transcript_source?: string | null
  latest_evaluation_total_rows?: number | null
  latest_evaluation_completed_rows?: number | null
  latest_evaluation_failed_rows?: number | null
  latest_evaluation_bulk_operation?: 'abort' | 'retry' | 'force_fail_pending' | null
  latest_evaluation_inference_mode?: 'sync' | 'batch' | null
  /** Server-derived phase of the latest run when it is batch mode and in flight. */
  latest_evaluation_batch_phase?: BatchRunPhase | null
  /** Any eval on this import still running / bulk op / in-flight rows. */
  any_evaluation_poll_active?: boolean
  created_at: string
  updated_at: string
  created_by_email?: string | null
  last_updated_by_email?: string | null
  voice_integration_id?: string | null
  platform_agents?: Array<{ id: string; name: string; medium?: string | null }>
  imported_agent_partial_id?: string | null
  window_start?: string | null
  window_end?: string | null
  discovery_status?: string | null
  paused_at?: string | null
  pause_reason?: string | null
  skip_counts?: Record<string, number>
}

export interface PlatformImportDiscoveryProgress {
  slices_total: number
  slices_completed: number
  slices_running: number
  slices_queued?: number
  slices_pending: number
  slices_failed: number
  listed_total: number
  percent: number
}

export interface PlatformImportRecordingsProgress {
  total: number
  completed: number
  failed: number
  processing: number
  pending: number
  queued?: number
  percent: number
}

export interface PlatformImportProgress {
  call_import_id: string
  provider: string | null
  dataset: string | null
  status: string
  discovery_status: string | null
  paused: boolean
  pause_reason: string | null
  phase:
    | 'discovering'
    | 'importing'
    | 'complete'
    | 'paused'
    | 'failed'
    | 'deleting'
    | 'stalled'
    | 'capped'
  overall_percent: number
  is_active: boolean
  calls_discovered: number
  skip_counts: Record<string, number>
  window_start?: string | null
  window_end?: string | null
  updated_at: string
  last_progress_at?: string | null
  backlog?: number | null
  inflight?: number | null
  rate_limited?: boolean
  slice_errors?: number
  discovery: PlatformImportDiscoveryProgress
  recordings: PlatformImportRecordingsProgress
}

export interface CallImportDetail extends CallImport {
  rows: CallImportRow[]
  /**
   * Total row count *after* applying the optional ``q`` search filter.
   * ``null`` when no filter is active ΓÇö paginate against ``total_rows``
   * in that case.
   */
  filtered_total_rows: number | null
  /**
   * Batch-wide aggregates of ``CallImportRow.diarised_transcript_status``.
   * The ``idle`` bucket (rows never touched by the transcribe/diarise
   * worker) is implicit: ``total_rows - (pending + running + completed
   * + failed)``. Lets the UI render a transcribe-and-diarise progress
   * bar without paginating through every row.
   */
  diarised_pending_rows: number
  diarised_running_rows: number
  diarised_completed_rows: number
  diarised_failed_rows: number
  platform_progress?: PlatformImportProgress | null
}

export interface CallImportListResponse {
  items: CallImport[]
  total: number
  page: number
  page_size: number
}

export interface CallImportUploadResponse {
  id: string
  total_rows: number
  status: CallImportStatus
  dataset: string | null
  tags: CallImportTag[]
  message: string
}

export interface CallImportManualAudioPresignUploadItem {
  row_id: string
  recording_s3_key: string
  conversation_id: string
  upload_url: string
  content_type: string
  filename: string
}

export interface CallImportManualAudioPresignResponse {
  call_import_id: string
  uploads: CallImportManualAudioPresignUploadItem[]
  total_rows: number
  status: CallImportStatus
  dataset: string | null
  tags: CallImportTag[]
  message: string
}

export interface CallImportSourceStagePresignResponse {
  call_import_id: string
  source_s3_key: string
  source_format: string
  upload_url: string
  content_type: string
}

/** One worksheet (or one CSV file synthesized as a single sheet). */
export interface CallImportPreviewSheet {
  /** Sheet name for xlsx; filename for csv. */
  name: string
  /** Column headers from the first non-empty row. */
  headers: string[]
  /** Approximate count of data rows (excludes the header row). */
  row_count: number
}

/**
 * Sheets / headers extracted server-side from an uploaded CSV or Excel
 * workbook. Drives the modal's column-mapping UI without forcing the
 * frontend to parse the file itself.
 */
export interface CallImportPreviewResponse {
  /** ``'csv'`` or ``'xlsx'``. */
  format: 'csv' | 'xlsx'
  sheets: CallImportPreviewSheet[]
}

export type MetricSelectionMode = 'single_choice' | 'multi_label'

export interface CallImportMetricSummary {
  id: string
  name: string
  metric_type: string | null
  description: string | null
  parent_metric_id?: string | null
  selection_mode?: MetricSelectionMode | null
  /** Only meaningful on multi_label parents; gates the Discovered
   *  Labels panel on the Flow tab. Defaults to false. */
  allow_discovery?: boolean
  custom_data_type?: string | null
  custom_config?: Record<string, unknown> | null
}

/** Per-metric LLM override (provider+model+optional credential + generation params). */
export interface CallImportEvaluationLLMOverride {
  provider?: string | null
  model?: string | null
  credential_id?: string | null
  llm_config?: LLMGenerationConfig | null
}

export interface CallImportEvaluation {
  id: string
  call_import_id: string
  organization_id: string
  /** User-supplied label for the run; null when not named. */
  name: string | null
  selected_metric_ids: string[]
  /** parent_id -> [child_id, ...] snapshot captured at run time. */
  selected_metric_groups?: Record<string, string[]> | null
  metrics: CallImportMetricSummary[]
  status:
    | 'pending'
    | 'running'
    | 'completed'
    | 'partial'
    | 'failed'
    | 'cancelled'
    | 'auto_aborted'
    | 'deleting'
  total_rows: number
  completed_rows: number
  failed_rows: number
  error_message: string | null
  /** Run-level LLM provider chosen by the user (null = legacy default). */
  llm_provider: string | null
  llm_model: string | null
  llm_credential_id: string | null
  llm_config?: LLMGenerationConfig | null
  metric_llm_overrides: Record<string, CallImportEvaluationLLMOverride> | null
  stt_provider: string | null
  stt_model: string | null
  stt_credential_id: string | null
  /**
   * Run-level LLM diariser config used when the worker auto-diarises
   * rows that are missing a diarised transcript.
   */
  diarisation_llm_provider?: string | null
  diarisation_llm_model?: string | null
  diarisation_llm_credential_id?: string | null
  diarisation_prompt?: string | null
  /**
   * Diarisation pipeline shape this run was created with.
   * - `stt_llm` (default) ΓÇö STT then an LLM diariser over the text.
   * - `llm_only` ΓÇö audio fed directly to a multimodal diariser LLM.
   * Surfaced so the retry / re-run UI can preselect the right mode.
   */
  transcribe_mode?: 'stt_llm' | 'llm_only'
  /**
   * Which transcript column this run scored against.
   * Defaults to `production` on legacy runs.
   */
  transcript_source: CallImportEvaluationTranscriptSource
  /**
   * Other evaluation ids created in the same Run Evaluation request.
   * Populated only on the POST response when the user ticked both
   * Production and Diarised. Empty array on all other reads.
   */
  sibling_evaluation_ids: string[]
  /** Distinct LLM API calls per evaluation row (one per unique model/config). */
  expected_llm_calls_per_row?: number | null
  started_at: string | null
  finished_at: string | null
  created_at: string
  updated_at: string
  created_by_email?: string | null
  last_updated_by_email?: string | null
  /**
   * Cached LLM-generated TLDR rendered above the Visualizations tab.
   * Populated lazily via ``POST /evaluations/{id}/insights``; null on
   * runs the user has not summarised yet.
   */
  tldr_summary?: EvaluationTldrSummary | null
  user_insights?: EvaluationUserInsightsState | null
  metric_clusters?: EvaluationMetricClustersState | null
  /**
   * True when the user opted into top-level metric discovery on the
   * Run Evaluation modal. Gates the Discovered metrics panel on the
   * evaluation detail Flow tab.
   */
  discover_new_metrics?: boolean
  /** ``sync`` (default) or opt-in provider batch inference. */
  inference_mode?: 'sync' | 'batch'
  /** Rows parked for the provider batch and not yet submitted. */
  batch_queued_rows?: number | null
  batch_jobs?: {
    id: string
    chunk_index: number
    attempt: number
    provider: string
    model: string
    bucket_key?: string
    status: string
    total_rows: number
    succeeded_rows: number
    failed_rows: number
    error_message?: string | null
    submitted_at?: string | null
    completed_at?: string | null
  }[]
  /**
   * Set while a bulk background operation (abort, force-fail, retry) is
   * still running. The UI disables other mutating actions until cleared.
   */
  bulk_operation?: 'abort' | 'force_fail_pending' | 'retry' | null
}

/**
 * LLM-generated narrative + bullet patterns for a single evaluation
 * run. Cached on the evaluation row so re-opening the Visualizations
 * tab doesn't auto-burn LLM tokens. ``is_stale`` is computed by the
 * backend at read time when ``completed_rows`` has grown since the
 * summary was generated.
 */
export interface EvaluationTldrSummary {
  narrative: string
  patterns: string[]
  metric_insights?: Record<string, string>
  generated_at: string
  generated_at_completed_rows: number
  provider?: string | null
  model?: string | null
  is_stale: boolean
}

export interface UserInsightCategory {
  label: string
  count: number
  share_pct: number
}

export interface UserInsightEvidenceTurn {
  speaker: string
  text: string
}

export interface UserInsightEvidence {
  conversation_id?: string | null
  quote: string
  turns?: UserInsightEvidenceTurn[]
}

export interface EvaluationUserInsightItem {
  id: string
  title: string
  categories: UserInsightCategory[]
  observation: string
  evidence: UserInsightEvidence
}

export interface EvaluationUserInsightsState {
  status: 'idle' | 'running' | 'completed' | 'failed' | 'cancelled'
  insights: EvaluationUserInsightItem[]
  overview?: string | null
  generated_at?: string | null
  generated_at_completed_rows: number
  progress?: {
    completed_llm_calls?: number
    total_llm_calls?: number
    completed_rows?: number
    total_rows?: number
    completed_batches?: number
    total_batches?: number
    phase?: string
    completed_selected_calls?: number
    total_selected_calls?: number
    current_metric_name?: string
    current_metric_index?: number
    total_metrics?: number
  } | null
  provider?: string | null
  model?: string | null
  llm_calls_used: number
  max_llm_calls?: number | null
  error_message?: string | null
  is_stale: boolean
  heartbeat_stale?: boolean
  transcript_source?: 'diarised' | 'production' | null
}

export type MetricClusterGapLabel =
  | 'LOGIC_GAP'
  | 'UNDERSPEC'
  | 'EXISTS_NO_TRIGGER'
  | 'MISSING'

export interface MetricSubCluster {
  id?: string
  label: string
  count: number
  share_pct: number
}

export interface MetricClusterEvidenceTurn {
  speaker: string
  text: string
}

export interface MetricClusterEvidence {
  conversation_id?: string | null
  evaluation_row_id?: string | null
  quote: string
  turns?: MetricClusterEvidenceTurn[]
}

export interface MetricCluster {
  id: string
  label: string
  gap_label: MetricClusterGapLabel
  level: number
  count: number
  share_pct: number
  sub_clusters: MetricSubCluster[]
  observation: string
  failure_reason?: string
  evidence: MetricClusterEvidence
  is_discovered: boolean
}

export interface MetricClusterGroup {
  metric_id: string
  metric_name: string
  flagged_count: number
  failure_reason?: string
  clusters: MetricCluster[]
}

export interface DiscoveredProblemCluster {
  id: string
  label: string
  gap_label: MetricClusterGapLabel
  count: number
  share_pct: number
  observation: string
  failure_reason?: string
  evidence: MetricClusterEvidence
}

export interface RcaRepeatedPatternRow {
  metric_id: string
  metric_name: string
  top_rca_patterns: string
  evidence_share_pct: number
  evidence_calls: number
  evidence_cluster_count?: number
  failure_reason: string
}

export interface RcaMetricHotspotRow {
  metric_id: string
  metric_name: string
  description: string
  metric_rate_pct: number
  flagged_calls: number
}

export interface RcaPromptAreaRow {
  label: string
  share_pct: number
  gap_label: MetricClusterGapLabel
}

export interface MetricClustersRcaSummary {
  total_clusters: number
  total_clustered_instances: number
  total_flagged_instances?: number
  analysed_calls: number
  repeated_patterns: RcaRepeatedPatternRow[]
  metric_hotspots: RcaMetricHotspotRow[]
  prompt_areas: RcaPromptAreaRow[]
}

export interface MetricFailurePolicy {
  metric_id: string
  failure_values: string[]
  failure_child_names?: string[]
  numeric_rule?: { op: 'lt' | 'lte' | 'gt' | 'gte'; threshold: number } | null
}

export interface MetricFailurePolicyValueCount {
  label: string
  count: number
}

export interface MetricFailurePolicyMetricPreview {
  metric_id: string
  metric_name: string
  metric_type?: string | null
  selection_mode?: string | null
  is_multi_label_parent: boolean
  value_counts: MetricFailurePolicyValueCount[]
  child_names: string[]
  row_count_by_value: Record<string, number>
  suggested_policy: MetricFailurePolicy
  effective_policy: MetricFailurePolicy
}

export interface MetricFailurePoliciesResponse {
  previews: MetricFailurePolicyMetricPreview[]
  policies: Record<string, MetricFailurePolicy>
  source: 'inferred' | 'user'
  updated_at?: string | null
}

export interface MetricClusterEligibleRow {
  evaluation_row_id: string
  conversation_id?: string | null
  row_index?: number | null
  flagged_metric_names: string[]
}

export interface MetricClusterEligibleRowsResponse {
  items: MetricClusterEligibleRow[]
  total: number
}

export interface MetricClusterGenerationScope {
  agent_id: string
  agent_name?: string | null
  scenario_ids?: string[]
  scenario_names?: string[]
  since?: string | null
  until?: string | null
  eligible_call_count?: number
  selected_call_count?: number
}

export interface EvaluatorResultClusterScopeSummary {
  job_id: string
  scope_key: string
  generation_scope: MetricClusterGenerationScope
  status: EvaluationMetricClustersState['status']
  generated_at?: string | null
  is_stale: boolean
  has_results: boolean
}

export interface EvaluatorResultClusterScopeListResponse {
  items: EvaluatorResultClusterScopeSummary[]
}

export interface EvaluationMetricClustersState {
  status: 'idle' | 'running' | 'completed' | 'failed' | 'cancelled'
  groups: MetricClusterGroup[]
  discovered_problems: DiscoveredProblemCluster[]
  overview?: string | null
  generated_at?: string | null
  generated_at_completed_rows: number
  progress?: {
    completed_llm_calls: number
    total_llm_calls: number
    completed_rows?: number
    total_rows?: number
    completed_batches?: number
    total_batches?: number
    phase?: string
    completed_selected_calls?: number
    total_selected_calls?: number
    current_metric_name?: string
    current_metric_index?: number
    total_metrics?: number
  } | null
  provider?: string | null
  model?: string | null
  llm_calls_used: number
  max_llm_calls?: number | null
  error_message?: string | null
  is_stale: boolean
  heartbeat_stale?: boolean
  selected_evaluation_row_ids?: string[]
  failure_policies?: Record<string, MetricFailurePolicy>
  failure_policies_source?: 'inferred' | 'user'
  failure_policies_updated_at?: string | null
  rca_summary?: MetricClustersRcaSummary | null
  generation_scope?: MetricClusterGenerationScope | null
}

export interface AgentFlowNode {
  id: string
  label: string
  node_type: 'start' | 'decision' | 'action' | 'terminal'
  position_x?: number | null
  position_y?: number | null
  prompt_excerpt?: string | null
  start_offset?: number | null
  end_offset?: number | null
}

export interface AgentFlowEdge {
  source: string
  target: string
  condition?: string | null
}

export interface AgentFlowGraph {
  nodes: AgentFlowNode[]
  edges: AgentFlowEdge[]
  generated_at?: string | null
  provider?: string | null
  model?: string | null
  layout_saved_at?: string | null
  prompt_content_hash?: string | null
  mapping_error?: string | null
  generation_error?: string | null
}

export interface ImportedAgent {
  id: string
  organization_id: string
  name: string
  description: string | null
  content: string
  tags: string[] | null
  current_version: number
  agent_flowchart?: AgentFlowGraph | null
  agent_flowchart_status?: string | null
  created_at: string
  updated_at: string
  created_by: string | null
}

export interface ImportedAgentDetail extends ImportedAgent {
  versions: PromptPartialVersion[]
}

export interface MetricPartialChild {
  name: string
  description: string
  example: string
}

export interface MetricPartialContent {
  schema_version: 1
  metric_kind: 'single' | 'category'
  description: string
  children?: MetricPartialChild[]
}

export interface MetricPartial {
  id: string
  organization_id: string
  name: string
  description: string | null
  content: string
  tags: string[] | null
  current_version: number
  created_at: string
  updated_at: string
  created_by: string | null
}

export interface MetricPartialDetail extends MetricPartial {
  versions: PromptPartialVersion[]
}

export interface PromptPartialVersion {
  id: string
  prompt_partial_id: string
  version: number
  content: string
  change_summary: string | null
  created_at: string
  created_by: string | null
}

export interface PromptImprovementSuggestion {
  id: string
  metric_id: string
  metric_name: string
  cluster_id: string
  cluster_label: string
  gap_label: MetricClusterGapLabel
  share_pct: number
  priority: 'high' | 'medium' | 'low'
  change_type?: 'edit' | 'add'
  target_section: string
  anchor_excerpt?: string
  current_gap: string
  suggested_text: string
  rationale: string
  flow_node_id?: string
  flow_node_label?: string
  review_status?: 'pending' | 'accepted' | 'rejected' | 'applied'
  edited_text?: string | null
}

export interface EvaluationPromptImprovementsState {
  status: 'idle' | 'running' | 'completed' | 'failed' | 'cancelled'
  imported_agent_id?: string | null
  imported_agent_name?: string | null
  suggestions: PromptImprovementSuggestion[]
  overview?: string | null
  generated_at?: string | null
  generated_at_completed_rows: number
  provider?: string | null
  model?: string | null
  error_message?: string | null
  is_stale: boolean
  heartbeat_stale?: boolean
  require_review?: boolean
  progress?: {
    completed_groups?: number
    total_groups?: number
    current_metric_name?: string
    current_metric_index?: number
    total_metrics?: number
    phase?: string
  } | null
}

export interface PromptPushRecord {
  id: string
  prompt_partial_id: string
  prompt_version: number
  provider: string
  external_agent_id: string
  external_agent_name?: string | null
  integration_id?: string | null
  evaluation_id?: string | null
  pushed_by?: string | null
  status: 'pushed' | 'failed' | string
  error_message?: string | null
  created_at: string
}

export interface PromptPushPreview {
  base_prompt: string
  live_prompt: string
  composed_prompt: string
  saved_prompt_matches_live?: boolean | null
  imported_agent_name?: string | null
  imported_agent_id?: string | null
  relinked_imported_agent?: boolean
  partial_current_version?: number
  partial_next_version?: number
  accepted_count: number
  rejected_count: number
  pending_count: number
  require_review: boolean
  can_push: boolean
  can_save_version?: boolean
  block_reason?: string | null
  save_block_reason?: string | null
  provider?: string | null
  external_agent_id?: string | null
  external_agent_name?: string | null
}

export interface PromptVersionPushPreview {
  live_prompt: string
  version_prompt: string
  version: number
  provider?: string | null
  external_agent_id?: string | null
  external_agent_name?: string | null
  can_push: boolean
  block_reason?: string | null
  drift_warning?: string | null
  is_current_version?: boolean
}

export interface MetricPeriodDelta {
  label: string
  detail: string
  why?: string | null
}

export interface CallImportEvaluationListResponse {
  items: CallImportEvaluation[]
  total: number
}

export interface CallImportEvaluationBaselineCandidate {
  evaluation_id: string
  name: string
  dataset: string
  period_label: string | null
  period_start: string | null
  period_end: string | null
  period_display: string
  completed_rows: number
  created_at: string
  is_default: boolean
}

export interface CallImportEvaluationBaselineCandidatesResponse {
  items: CallImportEvaluationBaselineCandidate[]
  default_evaluation_id: string | null
}

export interface CallImportEvaluationExportPart {
  part: number
  filename: string
  row_count: number
  byte_size: number
  download_url?: string | null
}

export interface CallImportEvaluationExportJob {
  id: string
  evaluation_id: string
  status: string
  format: 'csv' | 'xlsx' | string
  include_transcripts: boolean
  error_message?: string | null
  parts: CallImportEvaluationExportPart[]
}

export interface CallImportEvaluationPdfReport {
  id: string
  filename: string
  preview_url?: string | null
  download_url?: string | null
  created_at: string
  created_by?: string | null
  report_type: string
  vendor_name: string
  config_summary?: string | null
  storage_available?: boolean
  cache_hit?: boolean
}

export interface CallImportEvaluationPdfReportListItem {
  id: string
  filename?: string | null
  vendor_name: string
  report_type: string
  created_by?: string | null
  created_at: string
  config_summary?: string | null
  cache_fingerprint?: string | null
}

export interface CallImportEvaluationPdfReportListResponse {
  items: CallImportEvaluationPdfReportListItem[]
}

export interface CallImportEvaluationRow {
  id: string
  evaluation_id: string
  call_import_row_id: string
  row_index: number | null
  /** Mandatory identifier from the source batch (renamed from ``external_call_id``). */
  conversation_id: string | null
  transcript: string | null
  /** CSV-supplied production transcript from the source row. */
  production_transcript?: string | null
  /** Worker-produced diarised transcript from the source row. */
  diarised_transcript?: string | null
  raw_columns: Record<string, any> | null
  recording_url: string | null
  recording_date: string | null
  /**
   * S3 object key for the downloaded recording. Prefer this over
   * ``recording_url`` for playback ΓÇö we resolve it to a presigned URL
   * so audio plays from our storage instead of the (often expired)
   * provider URL.
   */
  recording_s3_key: string | null
  diarised_transcript_status?: string | null
  diarised_transcript_error?: string | null
  status: 'pending' | 'running' | 'completed' | 'failed' | 'skipped'
  /** Parked for provider batch (pending + batch-wait task). */
  batch_waiting?: boolean
  metric_scores: Record<string, any>
  error_message: string | null
  started_at: string | null
  finished_at: string | null
  created_at: string
  updated_at: string
}

export interface CallImportEvaluationRowListResponse {
  items: CallImportEvaluationRow[]
  total: number
  page: number
  page_size: number
}

// --- Retry (re-enqueue failed rows on an existing evaluation run) ---

export interface CallImportEvaluationRowRetryFilter {
  q?: string | null
  status?: string | null
}

export interface CallImportEvaluationRetryRequest {
  /**
   * Restrict the retry to a small explicit subset of evaluation rows.
   * Prefer ``row_filter`` for bulk select-all.
   */
  eval_row_ids?: string[]
  row_filter?: CallImportEvaluationRowRetryFilter | null

  /**
   * Optional LLM overrides. When provided, persisted onto the run so
   * future retries default to the new config. ``llm_provider`` and
   * ``llm_model`` must be sent together ΓÇö the backend 400s on
   * half-configured input.
   */
  llm_provider?: string
  llm_model?: string
  llm_credential_id?: string | null

  /**
   * Optional STT overrides (only meaningful when the run scores the
   * diarised transcript). Same paired-field rule as LLM.
   */
  stt_provider?: string
  stt_model?: string
  stt_credential_id?: string | null

  /**
   * When true, wipe the diarised transcript on every retried row so
   * the (possibly new) STT runs from scratch. Only takes effect for
   * diarised runs that have STT config.
   */
  transcribe_overwrite?: boolean
}

export interface CallImportEvaluationRetrySkippedItem {
  eval_row_id: string
  /**
   * Why this row was not re-enqueued. Known values:
   * - 'unknown' (id not in this run)
   * - 'in_progress' (status is pending/running)
   * - 'completed' (already successful)
   * - 'source_row_missing'
   */
  reason: 'unknown' | 'in_progress' | 'completed' | 'source_row_missing'
}

export interface CallImportEvaluationRetryResponse {
  requeued: number
  /**
   * Of those, how many were chained through a diarisation task first
   * because the diarised transcript was missing.
   */
  transcribe_requeued: number
  skipped: CallImportEvaluationRetrySkippedItem[]
}

export interface CallImportEvaluationBulkActionResponse {
  accepted: boolean
  target_count: number
  /** Background cancel/force-fail worker was queued (incl. diarisation-only abort). */
  worker_enqueued?: boolean
  evaluation_id: string
}

// --- Diarization / transcription ---

export interface CallImportRowSelectionFilter {
  q?: string | null
  diarised_status?: string | null
}

export interface CallImportTranscribeRequest {
  /**
   * Diarisation pipeline shape.
   * - `stt_llm` (default) ΓÇö STT produces plain text, then an LLM
   *   diariser splits it into agent/user turns. STT fields required.
   * - `llm_only` ΓÇö skip STT entirely and feed the audio bytes
   *   directly to a multimodal `diarization_llm_*` model along with
   *   `diarization_prompt`. STT fields MUST be omitted in this mode.
   */
  mode?: 'stt_llm' | 'llm_only'
  /** Required when `mode === 'stt_llm'`; must be null/omitted in `llm_only`. */
  stt_provider?: string | null
  /** Required when `mode === 'stt_llm'`; must be null/omitted in `llm_only`. */
  stt_model?: string | null
  credential_id?: string | null
  language?: string | null
  only_missing?: boolean
  overwrite_existing?: boolean
  row_ids?: string[]
  row_filter?: CallImportRowSelectionFilter | null
  /**
   * LLM diariser. In `stt_llm` mode it splits the STT plain-text into
   * agent/user turns; in `llm_only` mode it directly receives the
   * audio along with `diarization_prompt`. Always required.
   */
  diarization_llm_provider: string
  diarization_llm_model: string
  diarization_llm_credential_id?: string | null
  /**
   * Operator-supplied system prompt for the diariser LLM. NULL/empty
   * means "fall back to the canonical default" (see
   * ``getDiarisationDefaultPrompt``).
   */
  diarization_prompt?: string | null
}

export interface CallImportTranscribeResponse {
  queued: number
  skipped_rows: number
  skipped_reason_counts: Record<string, number>
  accepted?: boolean
}

export interface CallImportRowBulkDeleteResponse {
  deleted: number
  status?: 'completed' | 'accepted'
}

export interface CallImportRetryFailedRowsResponse {
  requeued: number
  enqueue_failed: number
  skipped: number
}

export interface CallImportDiarisationPromptDefaultResponse {
  prompt: string
}

// --- Aggregation / visualization payloads ---

export interface CallImportMetricHistogramBucket {
  x0: number
  x1: number
  count: number
}

export interface CallImportMetricValueCount {
  label: string
  count: number
}

/**
 * One unordered pair-count cell from a multi-label parent's
 * co-occurrence matrix. ``a`` and ``b`` are child label names with
 * ``a < b`` lexicographically; ``count`` is the number of rows on
 * which both labels fired together.
 */
export interface CallImportMetricLabelPair {
  a: string
  b: string
  count: number
}

export interface CallImportMetricAggregate {
  metric_id: string
  metric_name: string
  metric_type: string | null
  metric_category?: 'quality' | 'user_insight' | string
  /**
   * True when the metric is a multi-label classifier parent.
   * ``value_counts`` then lists per-child label tallies and one row
   * may contribute to several labels, so the chart layout has to
   * ignore the pie toggle (slices wouldn't sum to 100%) and the
   * n-badge represents rows scored, not label occurrences.
   */
  is_multi_label_parent?: boolean
  count: number
  skipped_count: number
  error_count: number
  mean: number | null
  median: number | null
  p25: number | null
  p75: number | null
  p95: number | null
  min: number | null
  max: number | null
  stddev: number | null
  histogram_buckets: CallImportMetricHistogramBucket[]
  /** Micro-averaged WER (production user words). Lower is better. */
  corpus_wer?: number | null
  /** Micro-averaged CER (production characters). Lower is better. */
  corpus_cer?: number | null
  value_counts: CallImportMetricValueCount[]
  /**
   * Pairwise label intersections for multi-label parent metrics.
   * Empty for everything else. The Visualizations tab reconstructs
   * a square symmetric matrix from these unordered pairs to render
   * the co-occurrence heatmap chart type.
   */
  co_occurrence?: CallImportMetricLabelPair[]
  /** Per-dimension tallies for Jev classification metrics. */
  classification_facets?: {
    yes_no: CallImportMetricValueCount[]
    choice: CallImportMetricValueCount[]
    level: CallImportMetricValueCount[]
  }
}

export interface CallImportEvaluationAggregateResponse {
  evaluation_id: string
  total_rows: number
  completed_rows: number
  failed_rows: number
  metrics: CallImportMetricAggregate[]
  period_deltas?: Record<string, MetricPeriodDelta>
  baseline_evaluation_id?: string | null
  failure_policies_source?: 'inferred' | 'user' | null
}

export interface EvaluatorResultsAggregateResponse {
  scope: string
  suite_id?: string | null
  agent_id?: string | null
  scenario_id?: string | null
  total_rows: number
  completed_rows: number
  failed_rows: number
  metrics: CallImportMetricAggregate[]
}

export interface DashboardOpsModelSpend {
  model: string
  role: string
  cost_usd: number
}

export interface DashboardOpsCostByAgent {
  agent_id: string
  agent_name: string
  llm_usd: number
  stt_usd: number
  tts_usd: number
  total_usd: number
  agent_usd: number
  simulator_usd: number
  judge_usd: number
  models: DashboardOpsModelSpend[]
}

export interface DashboardOpsModelDay {
  day: string
  model: string
  cost_usd: number
}

export interface DashboardOpsAgentDay {
  day: string
  agent_id: string
  role: string
  llm_usd: number
  stt_usd: number
  tts_usd: number
}

export interface DashboardOpsToolAgentDay {
  day: string
  agent_id: string
  agent_name: string
  calls: number
  errors: number
}

export interface DashboardOpsToolByTool {
  agent_id: string
  agent_name: string
  tool: string
  calls: number
  errors: number
}

export interface DashboardOpsToolCallsPerRun {
  agent_id: string
  agent_name: string
  runs: number
  calls: number
  avg_per_run: number
}

export interface DashboardOpsProviderTotal {
  provider: string
  calls: number
}

export interface DashboardOpsProviderDay {
  day: string
  provider: string
  calls: number
}

export interface DashboardOpsProviderAgent {
  agent_id: string
  agent_name: string
  provider: string
  calls: number
}

export interface DashboardOpsModelLayer {
  model: string
  usage_kind: string
  cost_usd: number
  usd_per_minute?: number | null
  usd_per_million_tokens?: number | null
}

export interface DashboardOpsPriceDay {
  day: string
  model: string
  usd_per_minute?: number | null
  usd_per_million_tokens?: number | null
}

export interface DashboardOpsRunDay {
  day: string
  completed: number
  failed: number
  duration_seconds: number
  duration_count: number
}

export interface DashboardOpsScoreDay {
  day: string
  metric_id: string
  score_sum: number
  score_count: number
}

export interface DashboardOpsAgentMetricCount {
  agent_id: string
  metric_count: number
}

export interface DashboardOpsDurationBucket {
  start_seconds: number
  end_seconds: number
  count: number
}

export interface EvaluatorResultsDashboardOpsResponse {
  cost_by_agent: DashboardOpsCostByAgent[]
  cost_by_model_day: DashboardOpsModelDay[]
  cost_by_agent_day: DashboardOpsAgentDay[]
  model_layers: DashboardOpsModelLayer[]
  price_by_day?: DashboardOpsPriceDay[]
  tool_calls_by_agent_day: DashboardOpsToolAgentDay[]
  tool_calls_by_tool: DashboardOpsToolByTool[]
  tool_calls_per_run: DashboardOpsToolCallsPerRun[]
  providers: DashboardOpsProviderTotal[]
  provider_by_day: DashboardOpsProviderDay[]
  provider_by_agent: DashboardOpsProviderAgent[]
  calls_with_no_tools: number
  run_days?: DashboardOpsRunDay[]
  score_days?: DashboardOpsScoreDay[]
  total_rows?: number
  completed_rows?: number
  failed_rows?: number
  metrics?: CallImportMetricAggregate[]
  agents?: EvaluatorResultsAgentSummary[]
  agent_metric_counts?: DashboardOpsAgentMetricCount[]
  duration_buckets?: DashboardOpsDurationBucket[]
  scenario_metric_means?: Array<{ scenario_id: string; mean: number; scored: number }>
}

export interface CallImportInsightsRunPoint {
  evaluation_id: string
  name: string | null
  created_at: string
  mean: number | null
  completed_rows: number
}

export interface CallImportInsightsMetric {
  metric_id: string
  metric_name: string
  metric_type: string | null
  latest: CallImportMetricAggregate | null
  trend: CallImportInsightsRunPoint[]
}

export interface CallImportInsightsResponse {
  call_import_id: string
  total_rows: number
  rows_with_transcript: number
  rows_without_transcript: number
  transcript_source_counts: Record<string, number>
  evaluation_count: number
  metrics: CallImportInsightsMetric[]
}

// --- Metrics hierarchy + flow visualization ---

export interface MetricSummary {
  id: string
  organization_id: string
  name: string
  description: string | null
  metric_type: string
  metric_category?: 'quality' | 'user_insight' | string
  trigger: string
  enabled: boolean
  is_default: boolean
  metric_origin: string
  supported_surfaces: string[]
  enabled_surfaces: string[]
  custom_data_type: string | null
  custom_config: Record<string, any> | null
  tags: string[] | null
  capture_rationale: boolean
  parent_metric_id: string | null
  selection_mode: MetricSelectionMode | null
  allow_discovery?: boolean
  /**
   * When true, this metric is a "transcript-compare judge": at
   * call-import evaluation time the worker feeds BOTH the production
   * transcript and the diarised transcript to the LLM as a labeled
   * pair, and the run's transcript_source toggle is ignored for this
   * metric. Mutually exclusive with parent_metric_id and selection_mode
   * ΓÇö comparison metrics stay standalone.
   */
  compare_transcripts?: boolean
  children?: MetricSummary[]
  created_at: string
  updated_at: string
  created_by: string | null
}

export interface MetricChildDraft {
  name: string
  description?: string | null
  enabled?: boolean
  capture_rationale?: boolean | null
  tags?: string[] | null
}

export interface MetricCreateWithChildrenPayload {
  name: string
  description?: string | null
  selection_mode: MetricSelectionMode
  enabled?: boolean
  supported_surfaces?: string[]
  enabled_surfaces?: string[]
  tags?: string[] | null
  allow_discovery?: boolean
  children: MetricChildDraft[]
}

export interface MetricFlowNode {
  id: string
  label: string
  count: number
  is_terminal: boolean
  is_discovered?: boolean
}

export interface MetricFlowEdge {
  source: string
  target: string
  count: number
}

export interface MetricFlowResponse {
  parent_metric_id: string
  parent_metric_name: string
  selection_mode: MetricSelectionMode | null
  nodes: MetricFlowNode[]
  edges: MetricFlowEdge[]
  total_rows: number
  rows_with_sequence: number
}

export interface DiscoveredLabel {
  key: string
  name: string
  description?: string | null
  sample_rationale?: string | null
  /**
   * Up to 3 distinct LLM rationales captured for this candidate
   * across rows. The Discovered Labels promote flow surfaces the
   * first 2 as an ``Examples:`` block on the new sub-metric's
   * rubric so the user starts with concrete cases in the prompt.
   */
  examples?: string[]
  count: number
}

export interface DiscoveredLabelsResponse {
  parent_metric_id: string
  items: DiscoveredLabel[]
}

/**
 * One LLM-discovered candidate TOP-LEVEL metric aggregated across all
 * rows of an evaluation. Mirrors :class:`DiscoveredLabel` but adds a
 * ``suggested_type`` field ΓÇö the LLM's guess at the best shape for
 * the new metric ΓÇö that the promote modal can pre-fill the type radio
 * with.
 */
export interface DiscoveredMetric {
  key: string
  name: string
  description?: string | null
  suggested_type: 'boolean' | 'rating' | 'category'
  sample_rationale?: string | null
  examples?: string[]
  count: number
}

export interface DiscoveredMetricsResponse {
  evaluation_id: string
  items: DiscoveredMetric[]
}

export interface ObservabilityCallAgent {
  id: string
  agent_id?: string | null
  name: string
}

export interface ObservabilityCallData {
  startedAt?: string
  started_at?: string
  endedAt?: string
  ended_at?: string
  from_phone_number?: string
  to_phone_number?: string
  endedReason?: string
  recording_s3_key?: string
  recording_url?: string
  duration_seconds?: number
  agent_name?: string
  _agent_ref?: string | number
  direction?: string
  messages?: Array<{ role: string; content: string; start_time?: number; end_time?: number }>
  live_transcript?: Array<{ role: string; content: string; timestamp?: string; start_time?: number }>
  metadata?: Record<string, unknown>
  call_short_id?: string
}

export interface ObservabilityCall {
  id: string
  call_short_id: string
  status?: string | null
  call_event?: string | null
  is_live?: boolean
  direction?: string | null
  source?: string | null
  provider_platform?: string | null
  provider_call_id?: string | null
  agent_id?: string | null
  agent?: ObservabilityCallAgent | null
  created_at?: string | null
  updated_at?: string | null
  call_data?: ObservabilityCallData | null
  live_transcript?: Array<{ role: string; content: string; timestamp?: string }>
  display_name?: string | null
}

// Harbor simulation runs (test agent ↔ production agent)
export type SimulationRunStatus =
  | 'queued'
  | 'preparing'
  | 'running'
  | 'ingesting'
  | 'completed'
  | 'failed'
  | 'cancelled'

export interface SimulationRunMetricSummary {
  metric_id: string
  name: string
  mean: number
  n: number
  pass_rate?: number
  scenario_ids?: string[]
  agent_ids?: string[]
}

export interface SimulationRunComboSummary {
  scenario_id: string
  scenario_name?: string | null
  persona_id: string
  persona_name?: string | null
  attempts: number
  passed: number
  mean_reward?: number | null
  tool_errors?: number
  tool_expectations_failed?: number
}

export interface SimulationRunToolRow {
  tool: string
  provider?: string | null
  calls: number
  errors: number
  mocked: number
  error_rate: number
  avg_latency_ms?: number | null
  trials: number
}

export interface SimulationRunToolSummary {
  total_calls: number
  errored_calls: number
  success_rate?: number | null
  trials_with_calls: number
  expectations_checked: number
  expectations_met_rate?: number | null
  tools: SimulationRunToolRow[]
}

export interface SimulationRunFailedTrialError {
  result_id: string
  scenario_id?: string | null
  scenario_name?: string | null
  persona_name?: string | null
  error_message: string
}

export interface SimulationRunSummary {
  n_trials: number
  n_completed: number
  n_failed: number
  n_passed: number
  failed_trial_errors?: SimulationRunFailedTrialError[]
  uses_success_criteria?: boolean
  pass_rate?: number | null
  mean_reward?: number | null
  golden_mean_reward?: number | null
  pass_all_rate?: number | null
  pass_any_rate?: number | null
  avg_turns?: number | null
  metrics: SimulationRunMetricSummary[]
  combos: SimulationRunComboSummary[]
  tools?: SimulationRunToolSummary | null
  harbor?: {
    n_errored_trials?: number | null
    n_retries?: number | null
    exception_stats?: Record<string, string[]>
  } | null
}

/** What answered on one side of a simulation (resolved when the run was created). */
export interface SimulationSideLlm {
  kind: 'llm' | 'live'
  provider?: string | null
  model?: string | null
  source: string
  label: string
  source_label: string
}

export interface SimulationLlms {
  production?: SimulationSideLlm | null
  test?: SimulationSideLlm | null
}

export interface SimulationRun {
  id: string
  run_id: string
  agent_id: string
  name?: string | null
  scenario_ids: string[]
  persona_ids: string[]
  metric_ids?: string[] | null
  metric_success_criteria?: MetricSuccessCriterion[] | null
  n_attempts: number
  n_concurrent: number
  pass_threshold: number
  production_llm_provider?: string | null
  production_llm_model?: string | null
  test_llm_provider?: string | null
  test_llm_model?: string | null
  resolved_llms?: SimulationLlms | null
  status: SimulationRunStatus
  expected_trials: number
  completed_trials: number
  failed_trials: number
  summary?: SimulationRunSummary | null
  error_message?: string | null
  harbor_job_name?: string | null
  has_artifacts: boolean
  cancel_requested: boolean
  started_at?: string | null
  finished_at?: string | null
  created_at?: string | null
}

export type SimulationSuccessCriteriaKind =
  | 'boolean'
  | 'rating'
  | 'number'
  | 'enum'
  | 'category_single'
  | 'category_multi'
  | 'classification'
  | 'text'

export interface MetricSuccessCriterionLabelRule {
  child_id: string
  expect: 'yes' | 'no'
}

export interface MetricSuccessCriterionClassificationQuestions {
  noul?: { success_when: 'yes' | 'no' }
  choice?: { success_values: string[] }
  score?: { success_values: string[] }
}

export interface MetricSuccessCriterion {
  metric_id: string
  kind: SimulationSuccessCriteriaKind
  success_when?: 'yes' | 'no'
  op?: 'lt' | 'lte' | 'gt' | 'gte'
  threshold?: number
  success_values?: string[]
  label_rules?: MetricSuccessCriterionLabelRule[]
  questions?: MetricSuccessCriterionClassificationQuestions
}

export interface SimulationRunCreate {
  agent_id: string
  name?: string
  scenario_ids: string[]
  persona_ids: string[]
  metric_ids: string[]
  metric_success_criteria: MetricSuccessCriterion[]
  n_attempts: number
  n_concurrent: number
  pass_threshold?: number
  production_llm_provider?: string | null
  production_llm_model?: string | null
  test_llm_provider?: string | null
  test_llm_model?: string | null
}

export interface SimulationTrialMetricScore {
  value: number | boolean | string | null
  type?: string
  metric_name?: string
  rationale?: string
  error?: string
  skipped?: string
  passed?: boolean
}

export interface SimulationTrial {
  id: string
  result_id: string
  harbor_trial_name?: string | null
  scenario_id?: string | null
  scenario_name?: string | null
  persona_id?: string | null
  persona_name?: string | null
  attempt_index?: number | null
  status: string
  reward?: number | null
  passed?: boolean | null
  turns: number
  metric_scores?: Record<string, SimulationTrialMetricScore> | null
  error_message?: string | null
  tool_call_count?: number
  tool_error_count?: number
  tool_expectations_met?: boolean | null
  created_at?: string | null
  updated_at?: string | null
}

export type SimulationToolCallStatus = 'ok' | 'error' | 'mocked'

/** One production-agent tool call (``call_data.tool_calls``). */
export interface SimulationToolCall {
  call_id?: string | null
  tool: string
  provider: string
  arguments: Record<string, unknown>
  status: SimulationToolCallStatus
  result_preview: string
  latency_ms: number
  side?: 'production' | 'test'
  turn_index?: number | null
  error?: string | null
  hit_count?: number
  documents?: string[]
}

export interface SimulationToolExpectationResult extends ExpectedToolCall {
  satisfied: boolean
  matched_calls: number
  reason?: string | null
}

export interface SimulationToolEvaluation {
  total_calls: number
  errored_calls: number
  success_rate?: number | null
  kb_calls: number
  kb_hit_rate?: number | null
  expectations: SimulationToolExpectationResult[]
  expectation_score?: number | null
  all_expectations_met?: boolean | null
  forbidden_violations: number
}

export interface SimulationTrajectoryStep {
  step_id: number
  source: 'system' | 'user' | 'agent'
  message: string
  timestamp?: string
  model_name?: string
  extra?: { latency_ms?: number } & Record<string, unknown>
  tool_calls?: Array<{
    tool_call_id: string
    function_name: string
    arguments: Record<string, unknown>
    extra?: { provider?: string; status?: SimulationToolCallStatus; latency_ms?: number } | null
  }>
  observation?: { results: Array<{ source_call_id?: string | null; content?: string | null }> }
}

export interface SimulationTrialDetail extends SimulationTrial {
  speaker_segments?: Array<{ speaker: string; text: string }> | null
  call_analysis?: { call_summary?: string; user_sentiment?: string; call_successful?: boolean } | null
  trajectory?: { steps: SimulationTrajectoryStep[] } | null
  tool_calls?: SimulationToolCall[] | null
  tool_evaluation?: SimulationToolEvaluation | null
  llms?: SimulationLlms | null
}

export interface SimulationFailureAnalysis {
  failed_trials: number
  /** metric_id -> human-readable success rule */
  success_rules: Record<string, string>
  metric_clusters: EvaluationMetricClustersState | null
  prompt_improvements: EvaluationPromptImprovementsState | null
}

export interface SimulationFailureAnalysisRequest {
  provider?: string
  model?: string
  credential_id?: string
  max_llm_calls?: number
}

export interface SimulationComposedPrompt {
  agent_id: string
  agent_name?: string | null
  base_prompt: string
  composed_prompt: string
  accepted_count: number
}

export interface SimulationRunPdfReportSections {
  run_summary: boolean
  failure_diagnostics: boolean
  prompt_improvements: boolean
  methodology: boolean
}

export type ToolConnectionType = 'mcp' | 'http' | 'postgres'
export type ToolSimulationMode = 'live' | 'mock_writes' | 'mock_all'
export type ToolSideEffect = 'read' | 'write'

export interface ToolConnectionTool {
  name: string
  exposed_name: string
  description?: string | null
  side_effect: ToolSideEffect
  input_schema?: Record<string, unknown> | null
}

/** External tool source (MCP server, HTTP API, Postgres) attachable to production agents. */
export interface ToolConnection {
  id: string
  name: string
  slug: string
  connection_type: ToolConnectionType
  preset?: string | null
  config: Record<string, unknown>
  simulation_mode: ToolSimulationMode
  /** Names of stored secrets (e.g. ``headers.Authorization``); values are never returned. */
  secret_keys: string[]
  tools: ToolConnectionTool[]
  last_tested_at?: string | null
  last_error?: string | null
  agent_count: number
  created_at?: string | null
  updated_at?: string | null
}

export interface ToolConnectionSecrets {
  headers?: Record<string, string>
  env?: Record<string, string>
  dsn?: string
}

export interface ToolConnectionCreate {
  name: string
  connection_type: ToolConnectionType
  preset?: string | null
  config: Record<string, unknown>
  secrets?: ToolConnectionSecrets
  simulation_mode: ToolSimulationMode
}

export interface AgentToolConnectionLink {
  tool_connection_id: string
  /** Raw tool names; null = every tool of the connection. */
  enabled_tools?: string[] | null
}

export interface AgentToolCatalogEntry {
  name: string
  description?: string | null
  source: string
  side_effect: ToolSideEffect
  simulation_behavior: 'live' | 'mocked'
}

/** Tool-use expectation on a scenario, checked on every simulation trial. */
export interface ExpectedToolCall {
  tool: string
  args_contains?: Record<string, string>
  min_calls?: number
  max_calls?: number | null
  must_succeed?: boolean
  forbidden?: boolean
  mock_response?: unknown
}
