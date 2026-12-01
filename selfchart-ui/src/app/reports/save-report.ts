import { Component, inject, input, linkedSignal, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { TranslatePipe } from '@ngx-translate/core';
import { ErrorMessages } from '../errors';
import { REPORT_TITLE_MAX_LENGTH, ReportsService } from './reports.service';

@Component({
  selector: 'app-save-report',
  imports: [RouterLink, TranslatePipe],
  templateUrl: './save-report.html',
})
export class SaveReport {
  readonly content = input.required<string>();

  private readonly reports = inject(ReportsService);
  private readonly errors = inject(ErrorMessages);

  protected readonly titleMaxLength = REPORT_TITLE_MAX_LENGTH;
  protected readonly open = linkedSignal({ source: this.content, computation: () => false });
  protected readonly title = linkedSignal({ source: this.content, computation: () => '' });
  protected readonly savedId = linkedSignal<string, number | null>({
    source: this.content,
    computation: () => null,
  });
  protected readonly saving = signal(false);
  protected readonly error = signal<string | null>(null);

  protected async save(): Promise<void> {
    const title = this.title().trim();
    if (!title || this.saving()) {
      return;
    }
    this.saving.set(true);
    this.error.set(null);
    try {
      this.savedId.set(await this.reports.save(title, this.content()));
      this.open.set(false);
    } catch (error) {
      this.error.set(this.errors.message(error));
    } finally {
      this.saving.set(false);
    }
  }
}
