import type { ReactNode } from 'react'
import { useLicenseStore } from '../../store/licenseStore'
import EnterpriseUpgrade from './EnterpriseUpgrade'
import { resolveEnterpriseGate } from './resolveEnterpriseGate'

export default function EnterpriseGate({
  feature,
  children,
}: {
  feature: string
  children: ReactNode
}) {
  const { isFeatureEnabled, isLoaded } = useLicenseStore()
  const view = resolveEnterpriseGate(isLoaded, isFeatureEnabled(feature))

  if (view === 'loading') {
    return (
      <div className="flex items-center justify-center h-64">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-gray-900" />
      </div>
    )
  }

  if (view === 'upgrade') {
    return <EnterpriseUpgrade feature={feature} />
  }

  return <>{children}</>
}
