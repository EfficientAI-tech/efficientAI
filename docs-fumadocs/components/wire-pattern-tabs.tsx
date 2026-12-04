'use client';

import { Tabs, TabsContent, TabsList, TabsTrigger } from 'fumadocs-ui/components/ui/tabs';
import { cn } from '@/lib/cn';
import type { ReactNode } from 'react';

type WirePatternTabsProps = {
  defaultValue: string;
  groupId?: string;
  children: ReactNode;
  className?: string;
};

export function WirePatternTabs({ defaultValue, groupId, children, className }: WirePatternTabsProps) {
  return (
    <Tabs
      defaultValue={defaultValue}
      groupId={groupId}
      persist
      className={cn('not-prose my-4 overflow-hidden rounded-xl border border-fd-border bg-fd-card shadow-sm', className)}
    >
      {children}
    </Tabs>
  );
}

export function WirePatternTabList({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <TabsList
      className={cn(
        'flex h-auto w-full justify-start gap-1 border-b border-fd-border bg-fd-muted/30 px-2 py-1.5',
        className,
      )}
    >
      {children}
    </TabsList>
  );
}

export function WirePatternTab({ value, children }: { value: string; children: ReactNode }) {
  return (
    <TabsTrigger
      value={value}
      className="cursor-pointer rounded-lg px-3 py-1.5 text-sm font-medium text-fd-muted-foreground data-[state=active]:bg-fd-card data-[state=active]:text-fd-primary data-[state=active]:shadow-sm"
    >
      {children}
    </TabsTrigger>
  );
}

export function WirePatternPanel({ value, children }: { value: string; children: ReactNode }) {
  return (
    <TabsContent value={value} className="mt-0 px-4 py-3 text-sm text-fd-muted-foreground prose prose-sm max-w-none">
      {children}
    </TabsContent>
  );
}