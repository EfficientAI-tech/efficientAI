import EnterpriseFeatureNotice from '../EnterpriseFeatureNotice'

export default function CallImportSchemasPage() {
  return (
    <EnterpriseFeatureNotice
      title="Call import schemas are not included"
      description="This open-source build does not manage call import schemas. Call imports are available in the EfficientAI enterprise edition."
    />
  )
}
