import './global.css';
import { Plus_Jakarta_Sans } from 'next/font/google';
import type { Metadata } from 'next';
import { DocsProvider } from '@/components/docs-provider';

const plusJakartaSans = Plus_Jakarta_Sans({
  subsets: ['latin'],
  display: 'swap',
  variable: '--font-docs-sans',
});

export const metadata: Metadata = {
  title: 'EfficientAI Docs',
  metadataBase: new URL(process.env.NEXT_PUBLIC_DOCS_BASE_URL ?? 'https://docs.efficientai.cloud'),
  icons: {
    icon: '/efficientai_logo_light.png',
    shortcut: '/efficientai_logo_light.png',
    apple: '/efficientai_logo_light.png',
  },
};

export default function Layout({ children }: LayoutProps<'/'>) {
  return (
    <html
      lang="en"
      className={`${plusJakartaSans.className} ${plusJakartaSans.variable}`}
      data-scroll-behavior="smooth"
      suppressHydrationWarning
    >
      <body className="flex min-h-screen flex-col antialiased">
        <DocsProvider>{children}</DocsProvider>
      </body>
    </html>
  );
}
