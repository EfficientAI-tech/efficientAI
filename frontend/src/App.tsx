import { lazy, Suspense, useEffect, useState } from 'react'
import { BrowserRouter, Routes, Route, Navigate, useParams, useLocation } from 'react-router-dom'
import { useAuthStore } from './store/authStore'
import { useLicenseStore } from './store/licenseStore'
import Layout from './components/Layout'

// Auth
import Login from './pages/auth/Login'
import InviteAccept from './pages/auth/InviteAccept'
import LoginCallback from '@enterprise/LoginCallback'
import SelectOrganization from './pages/auth/SelectOrganization'
import PlatformLogin from './pages/platform/PlatformLogin'
import PlatformAdmin from './pages/platform/PlatformAdmin'

// Dashboard
import Dashboard from './pages/dashboard/Dashboard'

// Usage
import UsagePage, { UsagePricingRedirect } from './pages/usage/UsagePage'

// Prompt Partials
import PromptPartials from './pages/promptPartials/PromptPartials'
import PromptsLayout from './pages/prompts/PromptsLayout'

// Agents
import AgentsWorkspace from './pages/agents/AgentsWorkspace'

// Personas
import Personas from './pages/personas/Personas'

// Scenarios
import Scenarios from './pages/scenarios/Scenarios'

// Knowledge bases
import { KnowledgeBaseDetail } from './pages/knowledgeBases'
import { ToolsHub } from './pages/toolConnections'

// Metrics
import MetricsLayout from './pages/metrics/MetricsLayout'
import MetricsManagement from './pages/metrics/MetricsManagement'
import { MetricsStudio, MetricsStudioRunDetail } from '@enterprise/metric_studio'

// Playground - Agent
import AgentPlayground from './pages/playground/agent/AgentPlayground'
import CallRecordingDetail from './pages/playground/agent/CallRecordingDetail'
import TestAgentResultDetail from './pages/playground/agent/TestAgentResultDetail'

// Playground - Voice
import { VoicePlayground } from '@enterprise/voice_playground'

// Evaluators
import EvaluateTestAgents from './pages/evaluators/evaluators/EvaluateTestAgents'
import EvaluatorDetail from './pages/evaluators/evaluators/EvaluatorDetail'

// Evaluator Results
import ResultsHub from './pages/evaluators/results/ResultsHub'
import {
  RedirectAgentScenarioToWorkspace,
  RedirectAgentSuiteToWorkspace,
  RedirectAgentWorkspaceToHub,
} from './pages/evaluators/results/ResultsAgentWorkspaceRedirects'
import ResultsUnassigned from './pages/evaluators/results/ResultsUnassigned'
import EvaluatorResultDetail from './pages/evaluators/results/EvaluatorResultDetail'
import EvaluationDetail from './pages/evaluators/results/EvaluationDetail'
import EvaluationsList from './pages/evaluators/results/EvaluationsList'
import SimulationRunDetail from './pages/simulations/SimulationRunDetail'
import RedTeamPage from './pages/redTeam/RedTeamPage'
import RedTeamRunDetail from './pages/redTeam/RedTeamRunDetail'

// Observability
import Observability from './pages/observability/Observability'
import ObservabilityCallDetail from './pages/observability/ObservabilityCallDetail'
import TestInsights from './pages/test-insights/TestInsights'
import CallTraceDetail from './pages/test-insights/CallTraceDetail'

// Alerting
import { AlertDetail, AlertHistory, Alerts } from '@enterprise/alerting'

// Configurations
import DataSources from './pages/configurations/DataSources'
import VoiceBundles from './pages/configurations/VoiceBundles'
import Integrations from './pages/configurations/Integrations'
import TelephonyNumbers from './pages/configurations/TelephonyNumbers'
import Settings from './pages/configurations/Settings'
import CronJobs from './pages/configurations/CronJobs'

// IAM
import IAM from './pages/iam/IAM'

// Profile
import Profile from './pages/profile/Profile'

// Prompt Optimization (Enterprise)
import PromptOptimization from './pages/promptOptimization/PromptOptimization'

// Judge Alignment (AlignEval-style hybrid integration)
import JudgeAlignment from './pages/judgeAlignment/JudgeAlignment'
import JudgeDatasetDetail from './pages/judgeAlignment/JudgeDatasetDetail'

// Enterprise
import EnterpriseUpgrade from './pages/enterprise/EnterpriseUpgrade'
import { WalkthroughProvider } from './context/WalkthroughContext'

// Public (no-auth) blind test form
import { BlindTestForm } from '@enterprise/voice_playground'

// Call Imports
import {
  CallImports,
  ChatImports,
  CallImportTagsPage,
  CallImportSchemasPage,
} from '@enterprise/call_imports'

const CallImportDetail = lazy(() =>
  import('@enterprise/call_imports').then((mod) => ({ default: mod.CallImportDetail })),
)
const CallImportEvaluationDetail = lazy(() =>
  import('@enterprise/call_imports').then((mod) => ({
    default: mod.CallImportEvaluationDetail,
  })),
)

function RouteSuspenseFallback() {
  return (
    <div className="flex items-center justify-center h-screen">
      <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-gray-900" />
    </div>
  )
}


function PreserveSearchRedirect({ to }: { to: string }) {
  const location = useLocation()
  return <Navigate to={`${to}${location.search}`} replace />
}

function PrivateRoute({ children }: { children: React.ReactNode }) {
  const { apiKey, user, sessionReady, bootstrapSession } = useAuthStore()
  const [bootstrapping, setBootstrapping] = useState(!sessionReady)

  useEffect(() => {
    let active = true
    bootstrapSession().finally(() => {
      if (active) setBootstrapping(false)
    })
    return () => {
      active = false
    }
  }, [bootstrapSession, sessionReady])

  if (bootstrapping || !sessionReady) {
    return (
      <div className="flex items-center justify-center h-screen">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-gray-900" />
      </div>
    )
  }

  if (!apiKey && !user) {
    return <Navigate to="/login" replace />
  }

  return <>{children}</>
}

function EnterpriseGate({ feature, children }: { feature: string; children: React.ReactNode }) {
  const { isFeatureEnabled, isLoaded } = useLicenseStore()

  if (!isLoaded) {
    return (
      <div className="flex items-center justify-center h-64">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-gray-900" />
      </div>
    )
  }

  if (!isFeatureEnabled(feature)) {
    return <EnterpriseUpgrade feature={feature} />
  }

  return <>{children}</>
}

function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/invite/:token" element={<InviteAccept />} />
        <Route path="/platform/login" element={<PlatformLogin />} />
        <Route path="/platform" element={<PlatformAdmin />} />
        <Route path="/login/callback" element={<LoginCallback />} />
        <Route path="/select-organization" element={<SelectOrganization />} />
        {/* Public blind test form - intentionally outside PrivateRoute and EnterpriseGate.
            Auth comes from the unguessable share token in the URL. */}
        <Route path="/blind-test/:token" element={<BlindTestForm />} />
        <Route
          path="/"
          element={
            <PrivateRoute>
              <WalkthroughProvider>
                <Layout />
              </WalkthroughProvider>
            </PrivateRoute>
          }
        >
          <Route index element={<Dashboard />} />
          <Route path="evaluations" element={<EvaluationsList />} />
          <Route path="evaluations/:id" element={<EvaluationDetail />} />
          <Route path="playground" element={<AgentPlayground />} />
          <Route path="playground/call-recordings/:callShortId" element={<CallRecordingDetail />} />
          <Route path="playground/test-agent-results/:id" element={<TestAgentResultDetail />} />
          <Route path="agents" element={<AgentsWorkspace />} />
          <Route path="agents/:id" element={<AgentsWorkspace />} />
          <Route path="personas" element={<Personas />} />
          <Route path="customer-prompts" element={<Navigate to="/personas" replace />} />
          <Route path="scenarios" element={<Scenarios />} />
          <Route path="knowledge-bases" element={<Navigate to="/tools?tab=knowledge-bases" replace />} />
          <Route path="knowledge-bases/:id" element={<KnowledgeBaseDetail />} />
          <Route path="tools" element={<ToolsHub />} />
          <Route path="metrics" element={<Navigate to="/metrics-management" replace />} />
          <Route path="integrations" element={<PreserveSearchRedirect to="/settings/integrations" />} />
          <Route path="telephony-numbers" element={<PreserveSearchRedirect to="/settings/telephony" />} />
          <Route path="data-sources" element={<PreserveSearchRedirect to="/settings/cloud-storage" />} />
          <Route path="voicebundles" element={<VoiceBundles />} />
          <Route path="evaluate-test-agents" element={<EvaluateTestAgents />} />
          <Route path="evaluate-test-agents/:id" element={<EvaluatorDetail />} />
          <Route path="metrics-management" element={<MetricsLayout />}>
            <Route index element={<MetricsManagement />} />
            <Route path="studio" element={<EnterpriseGate feature="metric_studio"><MetricsStudio /></EnterpriseGate>} />
            <Route path="studio/runs/:runId" element={<EnterpriseGate feature="metric_studio"><MetricsStudioRunDetail /></EnterpriseGate>} />
          </Route>
          <Route path="results" element={<ResultsHub />} />
          <Route path="results/unassigned" element={<ResultsUnassigned />} />
          <Route path="results/agents/:agentId" element={<RedirectAgentWorkspaceToHub />} />
          <Route
            path="results/agents/:agentId/suites/:suiteId"
            element={<RedirectAgentSuiteToWorkspace />}
          />
          <Route
            path="results/agents/:agentId/suites/:suiteId/scenarios/:scenarioId"
            element={<RedirectAgentScenarioToWorkspace />}
          />
          <Route path="results/:id" element={<EvaluatorResultDetail />} />
          <Route
            path="simulations/:runId"
            element={
              <EnterpriseGate feature="harbor_simulations">
                <SimulationRunDetail />
              </EnterpriseGate>
            }
          />
          <Route path="red-team" element={<RedTeamPage />} />
          <Route path="red-team/:runRef" element={<RedTeamRunDetail />} />
          <Route path="observability" element={<Observability />} />
          <Route path="observability/calls" element={<TestInsights />} />
          <Route path="observability/calls/:callShortId" element={<ObservabilityCallDetail />} />
          <Route path="observability/usage" element={<UsagePage />} />
          <Route path="calls" element={<PreserveSearchRedirect to="/observability/calls" />} />
          <Route path="calls/:traceId" element={<CallTraceDetail />} />
          <Route path="call-traces" element={<Navigate to="/observability/calls" replace />} />
          <Route path="call-traces/:traceId" element={<CallTraceDetail />} />
          <Route path="test-insights" element={<PreserveSearchRedirect to="/observability/calls" />} />
          <Route path="iam" element={<PreserveSearchRedirect to="/settings/members" />} />
          <Route path="usage" element={<PreserveSearchRedirect to="/observability/usage" />} />
          <Route path="usage/pricing" element={<UsagePricingRedirect />} />
          <Route
            path="workspace-members"
            element={<Navigate to="/settings/members?tab=workspace-members" replace />}
          />
          <Route path="profile" element={<Profile />} />
          <Route path="settings" element={<Navigate to="/settings/api-keys" replace />} />
          <Route path="settings/api-keys" element={<Settings />} />
          <Route path="settings/integrations" element={<Integrations />} />
          <Route path="settings/cloud-storage" element={<DataSources />} />
          <Route path="settings/telephony" element={<TelephonyNumbers />} />
          <Route path="settings/members" element={<IAM />} />
          <Route path="alerts" element={<EnterpriseGate feature="alerts"><Alerts /></EnterpriseGate>} />
          <Route path="alerts/history" element={<EnterpriseGate feature="alerts"><AlertHistory /></EnterpriseGate>} />
          <Route path="alerts/:id" element={<EnterpriseGate feature="alerts"><AlertDetail /></EnterpriseGate>} />
          <Route
            path="voice-playground"
            element={
              import.meta.env.VITE_IS_ENTERPRISE ? (
                <EnterpriseGate feature="voice_playground">
                  <VoicePlayground />
                </EnterpriseGate>
              ) : (
                <VoicePlayground />
              )
            }
          />
          <Route path="cron-jobs" element={<CronJobs />} />
          <Route path="configurations/cron-jobs" element={<Navigate to="/cron-jobs" replace />} />
          <Route path="prompts" element={<PromptsLayout />}>
            <Route index element={<Navigate to="partials" replace />} />
            <Route path="partials" element={<PromptPartials embedded />} />
            <Route path="partials/:id" element={<PromptPartials embedded />} />
            <Route path="optimization" element={<PromptOptimization embedded />} />
            <Route path="judge-alignment" element={<JudgeAlignment embedded />} />
            <Route path="judge-alignment/datasets/:datasetId" element={<JudgeDatasetDetail />} />
          </Route>
          <Route path="prompt-partials" element={<PreserveSearchRedirect to="/prompts/partials" />} />
          <Route path="prompt-partials/:id" element={<PromptPartialRedirect />} />
          <Route
            path="imported-agents"
            element={<Navigate to="/prompts/partials?kind=imported_agent" replace />}
          />
          <Route
            path="imported-agents/:id"
            element={<ImportedAgentRedirect />}
          />
          <Route
            path="call-imports"
            element={
              import.meta.env.VITE_IS_ENTERPRISE ? (
                <EnterpriseGate feature="call_imports"><CallImports /></EnterpriseGate>
              ) : (
                <CallImports />
              )
            }
          />
          <Route
            path="chat-imports"
            element={
              import.meta.env.VITE_IS_ENTERPRISE ? (
                <EnterpriseGate feature="call_imports"><ChatImports /></EnterpriseGate>
              ) : (
                <ChatImports />
              )
            }
          />
          <Route
            path="call-imports/tags"
            element={
              import.meta.env.VITE_IS_ENTERPRISE ? (
                <EnterpriseGate feature="call_imports"><CallImportTagsPage /></EnterpriseGate>
              ) : (
                <CallImportTagsPage />
              )
            }
          />
          <Route
            path="call-imports/schemas"
            element={
              import.meta.env.VITE_IS_ENTERPRISE ? (
                <EnterpriseGate feature="call_imports"><CallImportSchemasPage /></EnterpriseGate>
              ) : (
                <CallImportSchemasPage />
              )
            }
          />
          <Route
            path="call-imports/:id"
            element={
              import.meta.env.VITE_IS_ENTERPRISE ? (
                <EnterpriseGate feature="call_imports">
                  <Suspense fallback={<RouteSuspenseFallback />}>
                    <CallImportDetail />
                  </Suspense>
                </EnterpriseGate>
              ) : (
                <Suspense fallback={<RouteSuspenseFallback />}>
                  <CallImportDetail />
                </Suspense>
              )
            }
          />
          <Route
            path="call-imports/:id/evaluations/:evalId"
            element={
              import.meta.env.VITE_IS_ENTERPRISE ? (
                <EnterpriseGate feature="call_imports">
                  <Suspense fallback={<RouteSuspenseFallback />}>
                    <CallImportEvaluationDetail />
                  </Suspense>
                </EnterpriseGate>
              ) : (
                <Suspense fallback={<RouteSuspenseFallback />}>
                  <CallImportEvaluationDetail />
                </Suspense>
              )
            }
          />
          <Route path="prompt-optimization" element={<PreserveSearchRedirect to="/prompts/optimization" />} />
          <Route path="judge-alignment" element={<PreserveSearchRedirect to="/prompts/judge-alignment" />} />
          <Route path="judge-alignment/datasets/:datasetId" element={<JudgeDatasetRedirect />} />
        </Route>
      </Routes>
    </BrowserRouter>
  )
}

function PromptPartialRedirect() {
  const { id } = useParams<{ id: string }>()
  const location = useLocation()
  return <Navigate to={`/prompts/partials/${id}${location.search}`} replace />
}

function JudgeDatasetRedirect() {
  const { datasetId } = useParams<{ datasetId: string }>()
  const location = useLocation()
  return <Navigate to={`/prompts/judge-alignment/datasets/${datasetId}${location.search}`} replace />
}

function ImportedAgentRedirect() {
  const { id } = useParams<{ id: string }>()
  return (
    <Navigate to={`/prompts/partials/${id}?kind=imported_agent`} replace />
  )
}

export default App

