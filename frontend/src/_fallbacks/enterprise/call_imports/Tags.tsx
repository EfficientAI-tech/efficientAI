import EnterpriseFeatureNotice from '../EnterpriseFeatureNotice'

export default function CallImportTagsPage() {
  return (
    <EnterpriseFeatureNotice
      title="Call import tags are not included"
      description="This open-source build does not manage call import tags. Call imports are available in the EfficientAI enterprise edition."
    />
  )
}
