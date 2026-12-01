import { DOCUMENT } from '@angular/common';
import { Component, effect, inject } from '@angular/core';
import { RouterOutlet } from '@angular/router';
import { TranslateService } from '@ngx-translate/core';
import { ConfirmDialog } from './confirm/confirm-dialog';

@Component({
  imports: [ConfirmDialog, RouterOutlet],
  selector: 'app-root',
  templateUrl: './app.html',
  host: { class: 'block text-slate-900' },
})
export class App {
  private readonly translate = inject(TranslateService);
  private readonly document = inject(DOCUMENT);

  constructor() {
    effect(() => {
      const language = this.translate.currentLang();
      if (language) {
        this.document.documentElement.lang = language;
      }
    });
  }
}
