import EnterpriseFeatureNotice from '../EnterpriseFeatureNotice'

interface ScenarioMetricsFromScenariosModalProps {
  open: boolean
  onClose: () => void
  scenarios: unknown[]
  agents: unknown[]
  aiProviders: unknown[]
  defaultAgentId: string | null
}

export default function ScenarioMetricsFromScenariosModal({
  open,
}: ScenarioMetricsFromScenariosModalProps) {
  if (!open) return null

  return (
    <div className="fixed inset-0 bg-gray-500/75 flex items-center justify-center z-[9999] p-4 sm:p-6">
      <div className="bg-white rounded-xl shadow-xl w-full max-w-xl p-6">
        <EnterpriseFeatureNotice
          title="Scenario metrics are not included"
          description="This open-source build does not generate evaluation metrics from scenarios. Scenario metrics are available in the EfficientAI enterprise edition."
        />
      </div>
    </div>
  )
}
