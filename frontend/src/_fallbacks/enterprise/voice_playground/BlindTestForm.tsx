import EnterpriseFeatureNotice from '../EnterpriseFeatureNotice'

export default function BlindTestForm() {
  return (
    <EnterpriseFeatureNotice
      title="Blind tests are not included"
      description="This open-source build does not serve voice playground blind tests. Blind tests are available in the EfficientAI enterprise edition."
    />
  )
}
