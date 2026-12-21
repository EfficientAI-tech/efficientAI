import { Bell } from 'lucide-react'

interface EnterpriseFeatureNoticeProps {
  title: string
  description: string
}

export default function EnterpriseFeatureNotice({
  title,
  description,
}: EnterpriseFeatureNoticeProps) {
  return (
    <div className="max-w-xl mx-auto mt-16 bg-white border border-gray-200 rounded-lg p-8 text-center space-y-3">
      <Bell className="w-8 h-8 mx-auto text-amber-600" />
      <h1 className="text-lg font-semibold text-gray-900">{title}</h1>
      <p className="text-sm text-gray-700">{description}</p>
    </div>
  )
}
