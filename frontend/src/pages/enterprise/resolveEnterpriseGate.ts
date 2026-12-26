export type EnterpriseGateView = 'loading' | 'upgrade' | 'allow'

export function resolveEnterpriseGate(
  isLoaded: boolean,
  featureEnabled: boolean,
): EnterpriseGateView {
  if (!isLoaded) return 'loading'
  if (!featureEnabled) return 'upgrade'
  return 'allow'
}
