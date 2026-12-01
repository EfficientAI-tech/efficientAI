import type { AxiosInstance } from 'axios'
import type {
  RedTeamAttackDetail,
  RedTeamEntitlements,
  RedTeamLaunchResponse,
  RedTeamRun,
  RedTeamRunCreate,
  RedTeamRunDetail,
} from '../types/redTeam'

/** Red team runs; exposed as `apiClient.redTeam`. `runRef` is the 6-digit run_id or the uuid. */
export class RedTeamApi {
  constructor(private readonly client: AxiosInstance) {}

  async getEntitlements(): Promise<RedTeamEntitlements> {
    const response = await this.client.get('/api/v1/red-team-runs/entitlements')
    return response.data
  }

  async listRuns(agentId?: string | null, limit = 50): Promise<RedTeamRun[]> {
    const response = await this.client.get('/api/v1/red-team-runs', {
      params: { ...(agentId ? { agent_id: agentId } : {}), limit },
    })
    return response.data
  }

  /** `confirmed: false` returns the preview only; `confirmed: true` creates the run. */
  async launchRun(data: RedTeamRunCreate): Promise<RedTeamLaunchResponse> {
    const response = await this.client.post('/api/v1/red-team-runs', data)
    return response.data
  }

  async getRun(runRef: string): Promise<RedTeamRunDetail> {
    const response = await this.client.get(`/api/v1/red-team-runs/${runRef}`)
    return response.data
  }

  async getAttack(runRef: string, attackId: string): Promise<RedTeamAttackDetail> {
    const response = await this.client.get(`/api/v1/red-team-runs/${runRef}/attacks/${attackId}`)
    return response.data
  }

  async stopRun(runRef: string): Promise<RedTeamRun> {
    const response = await this.client.post(`/api/v1/red-team-runs/${runRef}/stop`)
    return response.data
  }

  async deleteRun(runRef: string, options?: { stopFirst?: boolean }): Promise<void> {
    if (options?.stopFirst) {
      await this.stopRun(runRef)
      const active = new Set(['queued', 'recon', 'attacking', 'reporting'])
      const deadline = Date.now() + 45_000
      let status = 'queued'
      while (Date.now() < deadline) {
        status = (await this.getRun(runRef)).status
        if (!active.has(status)) break
        await new Promise((resolve) => setTimeout(resolve, 1000))
      }
      if (active.has(status)) {
        throw new Error('The run is still stopping. Delete it after it finishes.')
      }
    }
    await this.client.delete(`/api/v1/red-team-runs/${runRef}`)
  }

  async downloadReport(runRef: string, format: 'pdf' | 'csv'): Promise<Blob> {
    const response = await this.client.get(`/api/v1/red-team-runs/${runRef}/report.${format}`, {
      responseType: 'blob',
    })
    return response.data
  }
}
