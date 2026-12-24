import { useEffect } from 'react'
import EnterpriseUpgrade from '../../../pages/enterprise/EnterpriseUpgrade'
import { useLicenseStore } from '../../../store/licenseStore'

export default function BlindTestForm() {
  const fetchLicense = useLicenseStore((state) => state.fetchLicense)

  useEffect(() => {
    void fetchLicense()
  }, [fetchLicense])

  return <EnterpriseUpgrade feature="voice_playground" />
}
