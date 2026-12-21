import { useState } from 'react'

const REGIONS = [
  { id: 'eu', label: 'EU Cloud', host: 'https://cloud.langfuse.com' },
  { id: 'us', label: 'US Cloud', host: 'https://us.cloud.langfuse.com' },
  { id: 'jp', label: 'Japan Cloud', host: 'https://jp.cloud.langfuse.com' },
  { id: 'hipaa', label: 'HIPAA Cloud', host: 'https://hipaa.cloud.langfuse.com' },
  { id: 'self_hosted', label: 'Self-hosted', host: '' },
]

export type LangfuseFormValue = {
  name: string
  secretKey: string
  publicKey: string
  projectId: string
  region: string
  host: string
}

export default function LangfuseIntegrationForm({
  value,
  onChange,
  isEditMode,
}: {
  value: LangfuseFormValue
  onChange: (next: LangfuseFormValue) => void
  isEditMode: boolean
}) {
  const [showAdvanced, setShowAdvanced] = useState(value.region === 'self_hosted')

  const update = (patch: Partial<LangfuseFormValue>) => onChange({ ...value, ...patch })

  return (
    <div className="space-y-4">
      <div>
        <label className="block text-sm font-medium text-gray-700 mb-1">Name</label>
        <input
          value={value.name}
          onChange={(e) => update({ name: e.target.value })}
          className="w-full px-3 py-2 border border-gray-300 rounded-lg"
          placeholder="Production Langfuse"
        />
      </div>
      <div>
        <label className="block text-sm font-medium text-gray-700 mb-1">Region *</label>
        <select
          value={value.region}
          onChange={(e) => {
            const region = e.target.value
            const preset = REGIONS.find((item) => item.id === region)
            setShowAdvanced(region === 'self_hosted')
            update({ region, host: preset?.host || value.host })
          }}
          className="w-full px-3 py-2 border border-gray-300 rounded-lg bg-white"
        >
          {REGIONS.map((region) => (
            <option key={region.id} value={region.id}>
              {region.label}
            </option>
          ))}
        </select>
      </div>
      {(showAdvanced || value.region === 'self_hosted') && (
        <div>
          <label className="block text-sm font-medium text-gray-700 mb-1">Host URL *</label>
          <input
            value={value.host}
            onChange={(e) => update({ host: e.target.value })}
            className="w-full px-3 py-2 border border-gray-300 rounded-lg"
            placeholder="https://langfuse.example.com"
          />
        </div>
      )}
      <div>
        <label className="block text-sm font-medium text-gray-700 mb-1">Project ID *</label>
        <input
          value={value.projectId}
          onChange={(e) => update({ projectId: e.target.value })}
          className="w-full px-3 py-2 border border-gray-300 rounded-lg"
          placeholder="clxxxx"
        />
      </div>
      <div>
        <label className="block text-sm font-medium text-gray-700 mb-1">
          Secret key {isEditMode ? '' : '*'}
        </label>
        <input
          type="password"
          value={value.secretKey}
          onChange={(e) => update({ secretKey: e.target.value })}
          className="w-full px-3 py-2 border border-gray-300 rounded-lg"
          placeholder={isEditMode ? 'Leave blank to keep the current key' : 'sk-lf-...'}
        />
      </div>
      <div>
        <label className="block text-sm font-medium text-gray-700 mb-1">Public key</label>
        <input
          value={value.publicKey}
          onChange={(e) => update({ publicKey: e.target.value })}
          className="w-full px-3 py-2 border border-gray-300 rounded-lg"
          placeholder="pk-lf-... (optional, for older Basic auth)"
        />
      </div>
    </div>
  )
}
