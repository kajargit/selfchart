import { Component, computed, inject } from '@angular/core';
import { TranslatePipe } from '@ngx-translate/core';
import { AuthService } from '../auth/auth.service';
import { Language } from '../i18n';
import { LanguageSwitch } from '../language-switch';
import { ApiKeyRow } from './api-key-row';
import { AuditLog } from './audit-log';
import { InstructionsEditor } from './instructions-editor';
import { SettingsService } from './settings.service';

@Component({
  selector: 'app-settings-page',
  imports: [ApiKeyRow, AuditLog, InstructionsEditor, LanguageSwitch, TranslatePipe],
  templateUrl: './settings-page.html',
  host: { class: 'block h-full overflow-y-auto' },
})
export class SettingsPage {
  private readonly auth = inject(AuthService);
  protected readonly settings = inject(SettingsService);

  protected readonly anthropicMissing = computed(
    () =>
      this.settings.apiKeys
        .value()
        ?.some((key) => key.provider === 'anthropic' && !key.configured) ?? false,
  );

  constructor() {
    this.settings.apiKeys.reload();
    this.settings.instructions.reload();
    this.settings.audit.reload();
  }

  protected async changeLanguage(language: Language): Promise<void> {
    await this.auth.setLanguage(language);
    this.settings.instructions.reload();
  }
}
