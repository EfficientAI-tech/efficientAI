import Link from 'fumadocs-core/link';

type Provider = {
  id: string;
  label: string;
  href: string;
  logo?: string;
};

type ProviderGroup = {
  label: string;
  providers: Provider[];
};

const groups: ProviderGroup[] = [
  {
    label: 'Voice platforms',
    providers: [
      { id: 'overview', label: 'Overview', href: '/docs/integrations/' },
      { id: 'retell', label: 'Retell', href: '/docs/integrations/retell/', logo: '/retellai.png' },
      { id: 'elevenlabs', label: 'ElevenLabs', href: '/docs/integrations/elevenlabs/', logo: '/elevenlabs.jpg' },
      { id: 'vapi', label: 'Vapi', href: '/docs/integrations/vapi/', logo: '/vapiai.jpg' },
      { id: 'smallest', label: 'Smallest', href: '/docs/integrations/smallest/', logo: '/smallest.jpeg' },
    ],
  },
  {
    label: 'Telephony',
    providers: [
      { id: 'plivo', label: 'Plivo', href: '/docs/integrations/plivo/', logo: '/plivo.png' },
      { id: 'twilio', label: 'Twilio', href: '/docs/integrations/twilio/' },
      { id: 'telnyx', label: 'Telnyx', href: '/docs/integrations/telnyx/' },
      { id: 'vobiz', label: 'Vobiz', href: '/docs/integrations/vobiz/', logo: '/vobiz.png' },
    ],
  },
];

function ProviderLink({ provider, isActive }: { provider: Provider; isActive: boolean }) {
  return (
    <Link
      href={provider.href}
      className={[
        'inline-flex items-center gap-2 rounded-md border border-transparent px-3 py-2 text-sm transition-colors',
        isActive
          ? 'bg-fd-primary/10 text-fd-primary'
          : 'text-fd-muted-foreground hover:bg-fd-accent/40 hover:text-fd-foreground',
      ].join(' ')}
    >
      {provider.logo ? (
        <img
          src={provider.logo}
          alt={`${provider.label} logo`}
          className="h-3.5 w-6 object-contain"
          loading="lazy"
        />
      ) : null}
      <span>{provider.label}</span>
    </Link>
  );
}

export function IntegrationProviderNav({ active }: { active: Provider['id'] }) {
  return (
    <div className="not-prose mb-5 space-y-3">
      {groups.map((group) => (
        <div key={group.label} className="overflow-x-auto rounded-lg bg-fd-card/20 p-2">
          <p className="mb-1.5 px-1 text-xs font-medium uppercase tracking-wide text-fd-muted-foreground">
            {group.label}
          </p>
          <div className="flex min-w-max items-center gap-2">
            {group.providers.map((provider) => (
              <ProviderLink key={provider.id} provider={provider} isActive={provider.id === active} />
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}