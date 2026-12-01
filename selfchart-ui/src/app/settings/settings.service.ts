import { HttpClient, httpResource } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { API_URL } from '../api.config';

export type Provider = 'anthropic' | 'garmin';

export const CHECKABLE_PROVIDERS: readonly Provider[] = ['anthropic', 'garmin'];

export interface ApiKeyStatus {
  provider: Provider;
  configured: boolean;
  last4: string | null;
  updated_at: string | null;
}

export interface AssistantInstructions {
  instructions: string;
  is_default: boolean;
  default: string;
}

export interface AuditEntry {
  id: number;
  created_at: string;
  event: string;
  details: Record<string, unknown>;
}

export const SETTINGS_URL = `${API_URL}/settings`;
const INSTRUCTIONS_URL = `${SETTINGS_URL}/assistant-instructions`;

@Injectable({ providedIn: 'root' })
export class SettingsService {
  private readonly http = inject(HttpClient);

  readonly apiKeys = httpResource<ApiKeyStatus[]>(() => `${SETTINGS_URL}/api-keys`);
  readonly instructions = httpResource<AssistantInstructions>(() => INSTRUCTIONS_URL);
  readonly audit = httpResource<AuditEntry[]>(() => `${SETTINGS_URL}/audit`);

  async saveApiKey(provider: Provider, apiKey: string, password: string): Promise<void> {
    await firstValueFrom(
      this.http.put<ApiKeyStatus>(`${SETTINGS_URL}/api-keys/${provider}`, {
        api_key: apiKey,
        password,
      }),
    );
    this.apiKeys.reload();
    this.audit.reload();
  }

  async checkApiKey(provider: Provider): Promise<void> {
    await firstValueFrom(this.http.post(`${SETTINGS_URL}/api-keys/${provider}/check`, null));
  }

  async saveInstructions(instructions: string): Promise<void> {
    this.instructions.set(
      await firstValueFrom(
        this.http.put<AssistantInstructions>(INSTRUCTIONS_URL, { instructions }),
      ),
    );
    this.audit.reload();
  }

  async resetInstructions(): Promise<void> {
    this.instructions.set(
      await firstValueFrom(this.http.delete<AssistantInstructions>(INSTRUCTIONS_URL)),
    );
    this.audit.reload();
  }
}
