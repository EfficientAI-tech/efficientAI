import { ChevronDown, Info } from 'lucide-react';
import type { ReactNode } from 'react';

type MdxDetailsProps = {
  title: string;
  children: ReactNode;
};

/** Collapsible aside for MDX — keeps the main doc scannable. */
export function MdxDetails({ title, children }: MdxDetailsProps) {
  return (
    <details className="not-prose my-3 group rounded-lg border border-fd-border/70 bg-fd-card/50 text-sm shadow-sm">
      <summary className="flex cursor-pointer list-none items-center gap-2 px-3 py-2.5 text-fd-foreground marker:content-none [&::-webkit-details-marker]:hidden">
        <Info className="size-4 shrink-0 text-fd-muted-foreground" aria-hidden />
        <span className="font-medium leading-snug">{title}</span>
        <ChevronDown
          className="ms-auto size-3.5 shrink-0 text-fd-muted-foreground transition-transform duration-200 group-open:rotate-180"
          aria-hidden
        />
      </summary>
      <div className="border-t border-fd-border/70 px-3 py-2.5 text-fd-muted-foreground [&_p]:my-0 [&_p+p]:mt-2 [&_ul]:my-2 [&_ul]:list-disc [&_ul]:ps-5 [&_li]:my-0.5">
        {children}
      </div>
    </details>
  );
}