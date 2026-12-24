import EnterpriseFeatureNotice from '../EnterpriseFeatureNotice'

export default function VoicePlayground() {
  return (
    <EnterpriseFeatureNotice
      title="Voice playground is not included"
      description="This open-source build does not run TTS comparisons or blind tests. Voice playground is available in the EfficientAI enterprise edition."
    />
  )
}
