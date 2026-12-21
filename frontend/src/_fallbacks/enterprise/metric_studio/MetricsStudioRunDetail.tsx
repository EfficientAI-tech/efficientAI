import EnterpriseFeatureNotice from '../EnterpriseFeatureNotice'

export default function MetricsStudioRunDetail() {
  return (
    <EnterpriseFeatureNotice
      title="Metric studio runs are not included"
      description="This open-source build does not store metric studio run results. Metric studio is available in the EfficientAI enterprise edition."
    />
  )
}
