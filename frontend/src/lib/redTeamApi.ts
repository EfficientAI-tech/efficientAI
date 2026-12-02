import type { AxiosInstance } from 'axios'
import type {
  RedTeamAttackDetail,
  RedTeamEntitlements,
  RedTeamLaunchResponse,
  RedTeamRun,
  RedTeamRunCreate,
  RedTeamRunDetail,
  RedTeamRunListParams,
  RedTeamRunListResponse,
} from '../types/redTeam'

/** Red team runs; exposed as `apiClient.redTeam`. `runRef` is the 6-digit run_id or the uuid. */
export class RedTeamApi {
  constructor(private readonly client: AxiosInstance) {}

  async getEntitlements(): Promise<RedTeamEntitlements> {
    const response = await this.client.get('/api/v1/red-team-runs/entitlements')
    return response.data
  }

  async listRuns(params: RedTeamRunListParams = {}): Promise<RedTeamRunListResponse> {
    const {
      agentId = null,
      intensity,
      modality,
      result,
      offset = 0,
      limit = 50,
    } = params
    const response = await this.client.get<RedTeamRunListResponse>('/api/v1/red-team-runs', {
      params: {
        offset,
        limit,
        ...(agentId ? { agent_id: agentId } : {}),
        ...(intensity ? { intensity } : {}),
        ...(modality ? { modality } : {}),
        ...(result ? { result } : {}),
      },
    })
    return response.data
  }

  /** `confirmed: false` returns the preview only; `confirmed: true` creates the run. */
  async launchRun(data: RedTeamRunCreate): Promise<RedTeamLaunchResponse> {
    const response = await this.client.post('/api/v1/red-team-runs', data)
    return response.data
  }

  async getRun(runRef: string, options?: { includeAttacks?: boolean }): Promise<RedTeamRunDetail> {
    const response = await this.client.get(`/api/v1/red-team-runs/${runRef}`, {
      params: { include_attacks: options?.includeAttacks !== false },
    })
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
