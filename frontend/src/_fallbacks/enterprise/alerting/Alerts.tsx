import EnterpriseFeatureNotice from '../EnterpriseFeatureNotice'

export default function Alerts() {
  return (
    <EnterpriseFeatureNotice
      title="Alerts are not included"
      description="This open-source build does not evaluate alert rules. Alerting is available in the EfficientAI enterprise edition."
    />
  )
}
