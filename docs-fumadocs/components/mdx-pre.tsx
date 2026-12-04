'use client';

import type { ComponentPropsWithoutRef, ReactNode } from 'react';
import { useMemo, useState } from 'react';
import { usePathname } from 'next/navigation';
import {
  CodeBlock,
  CodeBlockTab,
  CodeBlockTabs,
  CodeBlockTabsList,
  CodeBlockTabsTrigger,
} from 'fumadocs-ui/components/codeblock';
import { cn } from '@/lib/cn';
import { copyText } from '../lib/clipboard';
import { PythonIcon } from './python-icon';

function collectText(node: ReactNode): string {
  if (typeof node === 'string') return node;
  if (typeof node === 'number') return String(node);
  if (!node) return '';
  if (Array.isArray(node)) return node.map(collectText).join('');
  if (typeof node === 'object' && 'props' in node) {
    const children = (node as { props?: { children?: ReactNode } }).props?.children;
    return collectText(children);
  }
  return '';
}

function inferLanguage(className?: string): string {
  if (!className) return '';
  const langToken = className
    .split(/\s+/)
    .find((token) => token.startsWith('language-') || token.startsWith('lang-'));
  if (!langToken) return '';
  return langToken.replace(/^language-/, '').replace(/^lang-/, '').trim();
}

function inferTitleFromClassName(className?: string): string | undefined {
  if (!className) return undefined;
  const token = className.split(/\s+/).find((t) => t.startsWith('title-'));
  if (!token) return undefined;
  return decodeURIComponent(token.slice('title-'.length).replace(/_/g, ' '));
}

const PYTHON_BOX_LANGS = new Set(['bash', 'sh', 'shell', 'python', 'py', 'zsh']);

type PreProps = ComponentPropsWithoutRef<'pre'> & {
  'data-title'?: string;
  title?: string;
};

function PythonCommandBlock({ children, ...preProps }: PreProps) {
  const metaTitle = preProps['data-title'] ?? preProps.title ?? inferTitleFromClassName(preProps.className);
  const headerTitle = metaTitle ?? 'Python';

  return (
    <CodeBlockTabs defaultValue="python" className="not-prose my-4 sdk-python-command">
      <CodeBlockTabsList className="border-b border-fd-border px-1">
        <CodeBlockTabsTrigger value="python">
          <PythonIcon />
          <span>{headerTitle}</span>
        </CodeBlockTabsTrigger>
      </CodeBlockTabsList>
      <CodeBlockTab value="python" className="p-0">
        <CodeBlock allowCopy keepBackground className="my-0 border-0 rounded-none shadow-none">
          <pre
            {...preProps}
            className={cn('min-w-full w-max *:flex *:flex-col', preProps.className)}
          >
            {children}
          </pre>
        </CodeBlock>
      </CodeBlockTab>
    </CodeBlockTabs>
  );
}

export function MdxPre(props: PreProps) {
  const [copied, setCopied] = useState(false);
  const pathname = usePathname();
  const onSdkDocs = pathname?.startsWith('/docs/sdk') ?? false;

  const extracted = useMemo(() => {
    const codeNode = Array.isArray(props.children)
      ? props.children.find((child) => typeof child === 'object' && child && 'props' in child)
      : props.children;

    const codeClassName =
      typeof codeNode === 'object' && codeNode && 'props' in codeNode
        ? ((codeNode as { props?: { className?: string } }).props?.className ?? '')
        : '';
    const language = inferLanguage(codeClassName || props.className);
    const code = collectText(props.children).replace(/\n+$/, '');
    const markdown = ['```' + language, code, '```'].join('\n');

    return { language, markdown };
  }, [props.children, props.className]);

  async function copyMarkdown() {
    await copyText(extracted.markdown);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1400);
  }

  const metaTitle = props['data-title'] ?? props.title ?? inferTitleFromClassName(props.className);
  const shellLang = ['bash', 'sh', 'shell', 'zsh'].includes(extracted.language);
  const pythonLang = extracted.language === 'python' || extracted.language === 'py';
  const untitledPythonHeader = !metaTitle || metaTitle === 'Python';
  const usePythonCommandBox =
    untitledPythonHeader &&
    (pythonLang || (onSdkDocs && shellLang));

  if (usePythonCommandBox) {
    return <PythonCommandBlock {...props}>{props.children}</PythonCommandBlock>;
  }

  return (
    <div className="docs-code-block not-prose">
      <div className="docs-code-block-toolbar">
        <button type="button" onClick={copyMarkdown} className="docs-code-copy-markdown">
          {copied ? 'Copied' : 'Copy as Markdown'}
        </button>
      </div>
      <pre {...props} />
    </div>
  );
}