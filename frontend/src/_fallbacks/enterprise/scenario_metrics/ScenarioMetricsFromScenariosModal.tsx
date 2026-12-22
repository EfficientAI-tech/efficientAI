import { X } from 'lucide-react'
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
  onClose,
}: ScenarioMetricsFromScenariosModalProps) {
  if (!open) return null

  return (
    <div
      className="fixed inset-0 bg-gray-500/75 flex items-center justify-center z-[9999] p-4 sm:p-6"
      onClick={onClose}
    >
      <div
        className="bg-white rounded-xl shadow-xl w-full max-w-xl overflow-hidden"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="px-6 py-4 border-b border-gray-200 flex justify-end">
          <button
            type="button"
            onClick={onClose}
            className="text-gray-400 hover:text-gray-600"
            aria-label="Close"
          >
            <X className="h-5 w-5" />
          </button>
        </div>
        <div className="p-6">
          <EnterpriseFeatureNotice
            title="Scenario metrics are not included"
            description="This open-source build does not generate evaluation metrics from scenarios. Scenario metrics are available in the EfficientAI enterprise edition."
          />
        </div>
        <div className="px-6 py-4 border-t border-gray-200 bg-gray-50/80 flex justify-end">
          <button
            type="button"
            onClick={onClose}
            className="px-3 py-2 text-sm font-medium text-gray-700 border border-gray-300 rounded-lg hover:bg-gray-50"
          >
            Close
          </button>
        </div>
      </div>
    </div>
  )
}
