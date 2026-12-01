import { Component, computed, inject, input, linkedSignal, output, signal } from '@angular/core';
import { DomSanitizer } from '@angular/platform-browser';
import { TranslatePipe, TranslateService } from '@ngx-translate/core';
import { DateInput } from '../date-input/date-input';
import { ConfirmService } from '../confirm/confirm.service';
import { ErrorMessages } from '../errors';
import { LocalDatePipe, todayIso } from '../local-time';
import {
  Analysis,
  AnalysesService,
  AnalysisChanges,
  FILENAME_MAX_LENGTH,
  KIND_MAX_LENGTH,
} from './analyses.service';

@Component({
  selector: 'app-analysis-preview',
  imports: [DateInput, LocalDatePipe, TranslatePipe],
  templateUrl: './analysis-preview.html',
  host: { class: 'flex h-full flex-col' },
})
export class AnalysisPreview {
  readonly analysis = input.required<Analysis>();
  readonly deleted = output<void>();

  private readonly confirm = inject(ConfirmService);
  private readonly analyses = inject(AnalysesService);
  private readonly sanitizer = inject(DomSanitizer);
  private readonly errors = inject(ErrorMessages);
  private readonly translate = inject(TranslateService);

  protected readonly kinds = this.analyses.kinds;
  protected readonly filenameMaxLength = FILENAME_MAX_LENGTH;
  protected readonly kindMaxLength = KIND_MAX_LENGTH;
  protected readonly today = todayIso();
  protected readonly previewUrl = computed(() =>
    this.sanitizer.bypassSecurityTrustResourceUrl(this.analyses.fileUrl(this.analysis().id)),
  );
  protected readonly downloadUrl = computed(() => this.analyses.downloadUrl(this.analysis().id));

  protected readonly editing = linkedSignal({ source: this.analysis, computation: () => false });
  protected readonly filename = signal('');
  protected readonly studyDate = signal('');
  protected readonly kind = signal('');
  protected readonly busy = signal(false);
  protected readonly error = linkedSignal<Analysis, string | null>({
    source: this.analysis,
    computation: () => null,
  });

  protected edit(): void {
    const analysis = this.analysis();
    this.filename.set(analysis.filename);
    this.studyDate.set(analysis.study_date);
    this.kind.set(analysis.kind);
    this.error.set(null);
    this.editing.set(true);
  }

  protected async save(): Promise<void> {
    const analysis = this.analysis();
    const changes: AnalysisChanges = {};
    if (this.filename().trim() !== analysis.filename) {
      changes.filename = this.filename().trim();
    }
    if (this.studyDate() !== analysis.study_date) {
      changes.study_date = this.studyDate();
    }
    if (this.kind().trim() !== analysis.kind) {
      changes.kind = this.kind().trim();
    }
    if (!Object.keys(changes).length) {
      this.editing.set(false);
      return;
    }
    await this.run(async () => {
      await this.analyses.update(analysis.id, changes);
      this.editing.set(false);
    });
  }

  protected async remove(): Promise<void> {
    const analysis = this.analysis();
    const question = this.translate.instant('analyses.deleteConfirm', {
      filename: analysis.filename,
    });
    if (!(await this.confirm.confirmDelete(question))) {
      return;
    }
    await this.run(async () => {
      await this.analyses.delete(analysis.id);
      this.deleted.emit();
    });
  }

  private async run(action: () => Promise<void>): Promise<void> {
    if (this.busy()) {
      return;
    }
    this.busy.set(true);
    this.error.set(null);
    try {
      await action();
    } catch (error) {
      this.error.set(this.errors.message(error));
    } finally {
      this.busy.set(false);
    }
  }
}
