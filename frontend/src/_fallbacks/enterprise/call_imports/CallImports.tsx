import EnterpriseFeatureNotice from '../EnterpriseFeatureNotice'

export default function CallImports() {
  return (
    <EnterpriseFeatureNotice
      title="Call imports are not included"
      description="This open-source build does not import production calls or run batch evaluations on them. Call imports are available in the EfficientAI enterprise edition."
    />
  )
}
