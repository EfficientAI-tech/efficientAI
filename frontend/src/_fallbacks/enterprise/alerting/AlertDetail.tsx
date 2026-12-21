import EnterpriseFeatureNotice from '../EnterpriseFeatureNotice'

export default function AlertDetail() {
  return (
    <EnterpriseFeatureNotice
      title="Alert details are not included"
      description="This open-source build does not serve alert configuration. Alert details are available in the EfficientAI enterprise edition."
    />
  )
}
