import { useNavigate } from 'react-router-dom'
import { AlertCircle } from 'lucide-react'
import Logo from '../../components/Logo'

export default function LoginCallback() {
  const navigate = useNavigate()

  return (
    <div className="min-h-screen flex items-center justify-center bg-gradient-to-br from-amber-50 via-yellow-50 to-orange-50 py-12 px-4">
      <div className="max-w-md w-full text-center space-y-6">
        <Logo textSize="xl" />
        <AlertCircle className="w-8 h-8 mx-auto text-amber-600" />
        <div className="space-y-2">
          <h1 className="text-lg font-semibold text-gray-900">Enterprise SSO is not included</h1>
          <p className="text-sm text-gray-700">
            This open-source build supports local email and password sign-in.
            Single sign-on is available in the EfficientAI enterprise edition.
          </p>
        </div>
        <button
          type="button"
          onClick={() => navigate('/login', { replace: true })}
          className="text-sm font-medium text-primary-700 hover:text-primary-800"
        >
          Back to sign in
        </button>
      </div>
    </div>
  )
}
