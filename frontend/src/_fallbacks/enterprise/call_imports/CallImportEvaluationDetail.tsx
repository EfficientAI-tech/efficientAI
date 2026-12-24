import EnterpriseFeatureNotice from '../EnterpriseFeatureNotice'

export default function CallImportEvaluationDetail() {
  return (
    <EnterpriseFeatureNotice
      title="Call import evaluations are not included"
      description="This open-source build does not run batch evaluations on imported calls. Call imports are available in the EfficientAI enterprise edition."
    />
  )
}
