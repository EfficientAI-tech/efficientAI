import type { SdkAgentPromptId } from './sdk-agent-prompts';

const PROMPT_BY_SLUG: Record<string, SdkAgentPromptId> = {
  sdk: 'sdk-setup',
  'sdk/pipecat': 'pipecat',
  'sdk/livekit': 'livekit',
  'sdk/tracing': 'custom-tracing',
  'sdk/simulations': 'simulation-trace',
};

export function resolveSdkAgentPromptId(slugs: string[]): SdkAgentPromptId | null {
  if (slugs[0] !== 'sdk') return null;
  const key = slugs.length === 1 ? 'sdk' : `sdk/${slugs.slice(1).join('/')}`;
  return PROMPT_BY_SLUG[key] ?? null;
}