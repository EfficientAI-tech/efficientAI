import type { AuthProviderConfig } from '../../lib/api'

export async function buildAuthorizeUrl(
  _provider: AuthProviderConfig,
  _redirectUri: string
): Promise<string> {
  throw new Error('Enterprise SSO is not included in this build')
}

export async function exchangeAuthorizationCode(
  _provider: AuthProviderConfig,
  _code: string,
  _redirectUri: string
): Promise<string> {
  throw new Error('Enterprise SSO is not included in this build')
}

export function readPkceState(): string | null {
  return null
}
