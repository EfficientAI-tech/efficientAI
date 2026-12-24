import EnterpriseFeatureNotice from '../EnterpriseFeatureNotice'

export default function ChatImports() {
  return (
    <EnterpriseFeatureNotice
      title="Chat imports are not included"
      description="This open-source build does not import chat transcripts. Chat imports are available in the EfficientAI enterprise edition."
    />
  )
}
