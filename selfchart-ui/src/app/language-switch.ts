import { Component, inject, output } from '@angular/core';
import { TranslatePipe, TranslateService } from '@ngx-translate/core';
import { Language, LANGUAGES } from './i18n';

@Component({
  selector: 'app-language-switch',
  imports: [TranslatePipe],
  template: `
    <div
      role="group"
      [attr.aria-label]="'nav.language' | translate"
      class="inline-flex rounded-md border border-slate-300 bg-white p-0.5"
    >
      @for (language of languages; track language) {
        <button
          type="button"
          (click)="choose.emit(language)"
          [attr.aria-pressed]="current() === language"
          [title]="'languages.' + language | translate"
          class="rounded px-2.5 py-1 text-xs font-semibold"
          [class]="
            current() === language ? 'bg-brand-700 text-white' : 'text-slate-600 hover:bg-slate-100'
          "
        >
          {{ language.toUpperCase() }}
        </button>
      }
    </div>
  `,
})
export class LanguageSwitch {
  readonly choose = output<Language>();

  protected readonly languages = LANGUAGES;
  protected readonly current = inject(TranslateService).currentLang;
}
