'use client';

import { useState } from 'react';
import { copyText } from '../lib/clipboard';
import { SDK_AGENT_PROMPTS, type SdkAgentPromptId } from '../lib/sdk-agent-prompts';

export function CopyAgentPromptButton({ id }: { id: SdkAgentPromptId }) {
  const prompt = SDK_AGENT_PROMPTS[id]?.prompt;
  const [status, setStatus] = useState<'idle' | 'loading' | 'copied' | 'error'>('idle');

  if (!prompt) return null;

  async function handleCopy() {
    try {
      setStatus('loading');
      await copyText(prompt);
      setStatus('copied');
      window.setTimeout(() => setStatus('idle'), 1400);
    } catch {
      setStatus('error');
      window.setTimeout(() => setStatus('idle'), 1800);
    }
  }

  return (
    <button
      type="button"
      className="docs-action-link cursor-pointer"
      style={{ cursor: 'pointer' }}
      title="Paste this prompt into your agent"
      aria-label="Copy as prompt — paste this prompt into your agent"
      onClick={handleCopy}
    >
      {status === 'loading'
        ? 'Copying...'
        : status === 'copied'
          ? 'Copied as prompt'
          : status === 'error'
            ? 'Copy failed'
            : 'Copy as prompt'}
    </button>
  );
}