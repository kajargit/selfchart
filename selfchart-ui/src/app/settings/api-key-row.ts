import { Component, computed, inject, input, signal } from '@angular/core';
import { TranslatePipe } from '@ngx-translate/core';
import { ErrorMessages } from '../errors';
import { LocalTimePipe } from '../local-time';
import { ApiKeyStatus, CHECKABLE_PROVIDERS, SettingsService } from './settings.service';

@Component({
  selector: 'app-api-key-row',
  imports: [LocalTimePipe, TranslatePipe],
  templateUrl: './api-key-row.html',
  host: { class: 'block py-4' },
})
export class ApiKeyRow {
  readonly status = input.required<ApiKeyStatus>();

  private readonly settings = inject(SettingsService);
  private readonly errors = inject(ErrorMessages);

  protected readonly checkable = computed(() =>
    CHECKABLE_PROVIDERS.includes(this.status().provider),
  );
  protected readonly editing = signal(false);
  protected readonly apiKey = signal('');
  protected readonly password = signal('');
  protected readonly saving = signal(false);
  protected readonly error = signal<string | null>(null);
  protected readonly checking = signal(false);
  protected readonly checkResult = signal<{ ok: boolean; message: string } | null>(null);

  protected open(): void {
    this.apiKey.set('');
    this.password.set('');
    this.error.set(null);
    this.checkResult.set(null);
    this.editing.set(true);
  }

  protected close(): void {
    this.editing.set(false);
    this.apiKey.set('');
    this.password.set('');
  }

  protected async save(): Promise<void> {
    if (this.saving() || !this.apiKey().trim() || !this.password()) {
      return;
    }
    this.saving.set(true);
    this.error.set(null);
    try {
      await this.settings.saveApiKey(this.status().provider, this.apiKey().trim(), this.password());
      this.close();
    } catch (error) {
      this.error.set(this.errors.message(error));
    } finally {
      this.password.set('');
      this.saving.set(false);
    }
  }

  protected async check(): Promise<void> {
    this.checking.set(true);
    this.checkResult.set(null);
    try {
      await this.settings.checkApiKey(this.status().provider);
      this.checkResult.set({ ok: true, message: '' });
    } catch (error) {
      this.checkResult.set({ ok: false, message: this.errors.message(error) });
    } finally {
      this.checking.set(false);
    }
  }
}
