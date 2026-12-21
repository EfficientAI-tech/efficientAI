/**
 * Centralized provider configuration
 * Single source of truth for all provider metadata in the frontend
 */

import { ModelProvider, IntegrationPlatform, TelephonyProvider } from '../types/api'

export interface ProviderMetadata {
  label: string
  logo: string | null
  description: string
}

export const MODEL_PROVIDER_CONFIG: Record<ModelProvider, ProviderMetadata> = {
  [ModelProvider.OPENAI]: {
    label: 'OpenAI',
    logo: '/openai-logo.png',
    description: 'GPT models, Whisper, TTS',
  },
  [ModelProvider.ANTHROPIC]: {
    label: 'Anthropic',
    logo: '/anthropic.png',
    description: 'Claude models',
  },
  [ModelProvider.GOOGLE]: {
    label: 'Google',
    logo: '/geminiai.png',
    description: 'Gemini, Google Speech, Google TTS',
  },
  [ModelProvider.XAI]: {
    label: 'xAI (Grok)',
    logo: '/xai.svg',
    description: 'Grok models via xAI',
  },
  [ModelProvider.FIREWORKS]: {
    label: 'Fireworks AI',
    logo: '/fireworks.png',
    description: 'Hosted open-source LLMs via Fireworks',
  },
  [ModelProvider.COHERE]: {
    label: 'Cohere',
    logo: '/cohere.svg',
    description: 'Cohere command and embedding models',
  },
  [ModelProvider.MISTRAL]: {
    label: 'Mistral',
    logo: '/mistral.svg',
    description: 'Mistral and Mixtral models',
  },
  [ModelProvider.META]: {
    label: 'Meta',
    logo: '/metaai.png',
    description: 'Llama-family models',
  },
  [ModelProvider.TOGETHER]: {
    label: 'Together',
    logo: '/togetherai.svg',
    description: 'Hosted open-source models via Together',
  },
  [ModelProvider.OPENROUTER]: {
    label: 'OpenRouter',
    logo: '/openrouter.jpg',
    description: 'Route requests to many LLMs via OpenRouter (LiteLLM)',
  },
  [ModelProvider.TYPESAFE]: {
    label: 'TypeSafe',
    logo: '/typesafe.png',
    description: 'Jev decision classifiers via TypeSafe',
  },
  [ModelProvider.PERPLEXITY]: {
    label: 'Perplexity',
    logo: '/perplexity-ai.svg',
    description: 'Perplexity online LLM models',
  },
  [ModelProvider.AZURE]: {
    label: 'Azure',
    logo: '/azureai.png',
    description: 'Azure OpenAI, Azure Speech Services',
  },
  [ModelProvider.AWS]: {
    label: 'AWS',
    logo: '/AWS_logo.png',
    description: 'AWS Bedrock, Transcribe, Polly',
  },
  [ModelProvider.DEEPGRAM]: {
    label: 'Deepgram',
    logo: '/deepgram.png',
    description: 'Deepgram STT',
  },
  [ModelProvider.CARTESIA]: {
    label: 'Cartesia',
    logo: '/cartesia.jpg',
    description: 'Cartesia TTS',
  },
  [ModelProvider.ELEVENLABS]: {
    label: 'ElevenLabs',
    logo: '/elevenlabs.jpg',
    description: 'ElevenLabs TTS',
  },
  [ModelProvider.MURF]: {
    label: 'Murf',
    logo: '/murf.png',
    description: 'Murf TTS',
  },
  [ModelProvider.CUSTOM]: {
    label: 'Custom',
    logo: null,
    description: 'Custom AI provider',
  },
  [ModelProvider.SARVAM]: {
    label: 'Sarvam',
    logo: '/sarvam.png',
    description: 'Sarvam STT, TTS & LLM',
  },
  [ModelProvider.VOICEMAKER]: {
    label: 'VoiceMaker',
    logo: '/voiceMaker.png',
    description: 'VoiceMaker TTS',
  },
  [ModelProvider.SMALLEST]: {
    label: 'Smallest.ai',
    logo: '/smallest.jpeg',
    description: 'Smallest Pulse STT, Lightning TTS, and Atoms agents',
  },
}

export interface IntegrationPlatformMetadata {
  label: string
  logo: string | null
  description: string
  // Maps to ModelProvider for use in VoiceBundles (if applicable)
  modelProvider: ModelProvider | null
}

export const INTEGRATION_PLATFORM_CONFIG: Record<IntegrationPlatform, IntegrationPlatformMetadata> = {
  [IntegrationPlatform.RETELL]: {
    label: 'Retell AI',
    logo: '/retellai.png',
    description: 'Connect your Retell AI voice agents',
    modelProvider: null, // Voice AI platform, not a model provider
  },
  [IntegrationPlatform.VAPI]: {
    label: 'Vapi',
    logo: '/vapiai.jpg',
    description: 'Connect your Vapi voice AI agents',
    modelProvider: null, // Voice AI platform, not a model provider
  },
  [IntegrationPlatform.CARTESIA]: {
    label: 'Cartesia',
    logo: '/cartesia.jpg',
    description: 'Cartesia TTS for voice synthesis',
    modelProvider: ModelProvider.CARTESIA,
  },
  [IntegrationPlatform.ELEVENLABS]: {
    label: 'ElevenLabs',
    logo: '/elevenlabs.jpg',
    description: 'ElevenLabs TTS for voice synthesis',
    modelProvider: ModelProvider.ELEVENLABS,
  },
  [IntegrationPlatform.DEEPGRAM]: {
    label: 'Deepgram',
    logo: '/deepgram.png',
    description: 'Deepgram STT for speech recognition',
    modelProvider: ModelProvider.DEEPGRAM,
  },
  [IntegrationPlatform.MURF]: {
    label: 'Murf',
    logo: '/murf.png',
    description: 'Murf TTS for voice synthesis',
    modelProvider: ModelProvider.MURF,
  },
  [IntegrationPlatform.SARVAM]: {
    label: 'Sarvam',
    logo: '/sarvam.png',
    description: 'Sarvam STT, TTS & LLM for voice AI',
    modelProvider: ModelProvider.SARVAM,
  },
  [IntegrationPlatform.VOICEMAKER]: {
    label: 'VoiceMaker',
    logo: '/voiceMaker.png',
    description: 'VoiceMaker TTS for voice synthesis',
    modelProvider: ModelProvider.VOICEMAKER,
  },
  [IntegrationPlatform.SMALLEST]: {
    label: 'Smallest.ai',
    logo: '/smallest.jpeg',
    description: 'Smallest Atoms agents with Pulse STT and Lightning TTS',
    modelProvider: ModelProvider.SMALLEST,
  },
  [IntegrationPlatform.LANGFUSE]: {
    label: 'Langfuse',
    logo: '/langfuse.svg',
    description: 'Import historical Langfuse traces into EfficientAI',
    modelProvider: null,
  },
}

// Helper functions
export const getProviderLabel = (provider: ModelProvider): string =>
  MODEL_PROVIDER_CONFIG[provider]?.label ?? provider

export const getProviderLogo = (provider: ModelProvider): string | null =>
  MODEL_PROVIDER_CONFIG[provider]?.logo ?? null

export const getProviderDescription = (provider: ModelProvider): string =>
  MODEL_PROVIDER_CONFIG[provider]?.description ?? ''

export const getIntegrationPlatformLabel = (platform: IntegrationPlatform): string =>
  INTEGRATION_PLATFORM_CONFIG[platform]?.label ?? platform

export const getIntegrationPlatformLogo = (platform: IntegrationPlatform): string | null =>
  INTEGRATION_PLATFORM_CONFIG[platform]?.logo ?? null

export const mapIntegrationToModelProvider = (platform: IntegrationPlatform): ModelProvider | null =>
  INTEGRATION_PLATFORM_CONFIG[platform]?.modelProvider ?? null


// --- Telephony provider configuration ---

export interface TelephonyProviderMetadata {
  label: string
  logo: string | null
  description: string
  fields: { key: string; label: string; required: boolean; type: 'text' | 'password' }[]
}

export const TELEPHONY_PROVIDER_CONFIG: Record<TelephonyProvider, TelephonyProviderMetadata> = {
  [TelephonyProvider.PLIVO]: {
    label: 'Plivo',
    logo: '/plivo.png',
    description: 'Voice telephony, SIP routing, voice OTP, and number masking',
    fields: [
      { key: 'auth_id', label: 'Auth ID', required: true, type: 'password' },
      { key: 'auth_token', label: 'Auth Token', required: true, type: 'password' },
      { key: 'verify_app_uuid', label: 'Verify App UUID', required: false, type: 'text' },
      { key: 'sip_domain', label: 'SIP Domain', required: false, type: 'text' },
    ],
  },
  [TelephonyProvider.EXOTEL]: {
    label: 'Exotel',
    logo: '/exotel.jpg',
    description: 'Voice telephony, applet routing, voice OTP, and masking workflows',
    fields: [
      { key: 'auth_id', label: 'API Key', required: true, type: 'password' },
      { key: 'auth_token', label: 'API Token', required: true, type: 'password' },
      { key: 'voice_app_id', label: 'Account SID', required: true, type: 'text' },
      { key: 'verify_app_uuid', label: 'Verification App ID', required: false, type: 'text' },
      { key: 'sip_domain', label: 'API Host', required: false, type: 'text' },
    ],
  },
  [TelephonyProvider.VOBIZ]: {
    label: 'Vobiz',
    logo: '/vobiz.png',
    description: 'Import your Vobiz DIDs for inbound routing and outbound caller ID',
    fields: [
      { key: 'auth_id', label: 'Auth ID', required: true, type: 'password' },
      { key: 'auth_token', label: 'Auth Token', required: true, type: 'password' },
    ],
  },
  [TelephonyProvider.TWILIO]: {
    label: 'Twilio',
    logo: '/twilio.svg',
    description: 'Programmable SMS, WhatsApp, and voice Media Streams',
    fields: [
      { key: 'auth_id', label: 'Account SID', required: true, type: 'text' },
      { key: 'auth_token', label: 'Auth Token', required: true, type: 'password' },
    ],
  },
  [TelephonyProvider.TELNYX]: {
    label: 'Telnyx',
    logo: '/telnyx-mark.png',
    description: 'Voice and SMS',
    fields: [
      { key: 'auth_id', label: 'Connection ID', required: true, type: 'text' },
      { key: 'auth_token', label: 'API Key', required: true, type: 'password' },
      { key: 'voice_app_id', label: 'Messaging profile ID', required: false, type: 'text' },
      { key: 'verify_app_uuid', label: 'Webhook public key (inbound SMS)', required: true, type: 'password' },
    ],
  },
  [TelephonyProvider.META_WHATSAPP]: {
    label: 'WhatsApp (Meta)',
    logo: '/whatsapp.svg',
    description: 'WhatsApp Cloud API for messaging evals',
    fields: [
      { key: 'auth_id', label: 'Phone number ID', required: true, type: 'text' },
      { key: 'auth_token', label: 'Access token', required: true, type: 'password' },
      { key: 'voice_app_id', label: 'WhatsApp Business Account ID (WABA)', required: true, type: 'text' },
    ],
  },
}

export const getTelephonyProviderLabel = (provider: TelephonyProvider): string =>
  TELEPHONY_PROVIDER_CONFIG[provider]?.label ?? provider

export const getTelephonyProviderLogo = (provider: TelephonyProvider): string | null =>
  TELEPHONY_PROVIDER_CONFIG[provider]?.logo ?? null

export const getTelephonyProviderDescription = (provider: TelephonyProvider): string =>
  TELEPHONY_PROVIDER_CONFIG[provider]?.description ?? ''
