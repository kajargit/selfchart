import { Component, inject, input } from '@angular/core';
import { TranslatePipe, TranslateService } from '@ngx-translate/core';
import { LocalTimePipe } from '../local-time';
import { AuditEntry } from './settings.service';

@Component({
  selector: 'app-audit-log',
  imports: [LocalTimePipe, TranslatePipe],
  template: `
    @if (entries().length) {
      <ul class="divide-y divide-slate-100 text-sm">
        @for (entry of entries(); track entry.id) {
          <li class="flex flex-wrap justify-between gap-x-4 gap-y-0.5 py-2">
            <span>{{ describe(entry) }}</span>
            <span class="text-slate-500 tabular-nums">{{ entry.created_at | localTime }}</span>
          </li>
        }
      </ul>
    } @else {
      <p class="text-sm text-slate-500">{{ 'settings.audit.empty' | translate }}</p>
    }
  `,
})
export class AuditLog {
  readonly entries = input.required<AuditEntry[]>();

  private readonly translate = inject(TranslateService);

  protected describe(entry: AuditEntry): string {
    const details = entry.details;
    switch (entry.event) {
      case 'api_key_changed':
        return this.translate.instant(
          details['old_last4'] ? 'settings.audit.apiKeyChanged' : 'settings.audit.apiKeyAdded',
          {
            provider: this.translate.instant(`settings.providers.${details['provider']}.name`),
            old: details['old_last4'],
            new: details['new_last4'],
          },
        );
      case 'assistant_instructions_changed':
        return this.translate.instant(
          details['is_default']
            ? 'settings.audit.instructionsReset'
            : 'settings.audit.instructionsChanged',
        );
      default:
        return entry.event;
    }
  }
}
