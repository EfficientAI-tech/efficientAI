import EnterpriseFeatureNotice from '../EnterpriseFeatureNotice'

export default function CallImportDetail() {
  return (
    <EnterpriseFeatureNotice
      title="Call imports are not included"
      description="This open-source build does not show imported call batches. Call imports are available in the EfficientAI enterprise edition."
    />
  )
}
