import EnterpriseFeatureNotice from '../EnterpriseFeatureNotice'

export default function AlertHistory() {
  return (
    <EnterpriseFeatureNotice
      title="Alert history is not included"
      description="This open-source build does not store alert incidents. Alert history is available in the EfficientAI enterprise edition."
    />
  )
}
