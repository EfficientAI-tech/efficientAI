import { X } from 'lucide-react'
import EnterpriseUpgrade from '../../../pages/enterprise/EnterpriseUpgrade'

interface LlmGatewaySettingsModalProps {
  open: boolean
  onClose: () => void
  gatewayRoutingAllowed: boolean
}

export default function LlmGatewaySettingsModal({
  open,
  onClose,
}: LlmGatewaySettingsModalProps) {
  if (!open) return null

  return (
    <div
      className="fixed inset-0 bg-gray-500/75 flex items-center justify-center z-[9999] p-4 sm:p-6"
      onClick={onClose}
    >
      <div
        className="bg-white rounded-xl shadow-xl w-full max-w-2xl overflow-hidden"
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
        <EnterpriseUpgrade feature="llm_gateway" />
      </div>
    </div>
  )
}
