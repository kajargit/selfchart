import { Component, inject, output, signal } from '@angular/core';
import { TranslatePipe } from '@ngx-translate/core';
import { DateInput } from '../date-input/date-input';
import { ErrorMessages } from '../errors';
import { todayIso } from '../local-time';
import {
  ALLOWED_EXTENSIONS,
  Analysis,
  AnalysesService,
  fileProblem,
  KIND_MAX_LENGTH,
  MAX_FILE_MB,
} from './analyses.service';

@Component({
  selector: 'app-upload-form',
  imports: [DateInput, TranslatePipe],
  templateUrl: './upload-form.html',
  host: { class: 'block h-full overflow-y-auto' },
})
export class UploadForm {
  readonly uploaded = output<Analysis>();
  readonly cancelled = output<void>();

  private readonly analyses = inject(AnalysesService);
  private readonly errors = inject(ErrorMessages);

  protected readonly kinds = this.analyses.kinds;
  protected readonly accept = ALLOWED_EXTENSIONS.join(',');
  protected readonly maxMb = MAX_FILE_MB;
  protected readonly kindMaxLength = KIND_MAX_LENGTH;
  protected readonly today = todayIso();
  protected readonly file = signal<File | null>(null);
  protected readonly studyDate = signal('');
  protected readonly kind = signal('');
  protected readonly busy = signal(false);
  protected readonly error = signal<string | null>(null);

  protected chooseFile(input: HTMLInputElement): void {
    const file = input.files?.[0] ?? null;
    this.file.set(file);
    const problem = file ? fileProblem(file) : null;
    this.error.set(problem ? this.errors.message(problem) : null);
  }

  protected ready(): boolean {
    const file = this.file();
    return !!file && !fileProblem(file) && !!this.studyDate() && !!this.kind().trim();
  }

  protected async submit(): Promise<void> {
    const file = this.file();
    if (!file || !this.ready() || this.busy()) {
      return;
    }
    this.busy.set(true);
    this.error.set(null);
    try {
      this.uploaded.emit(await this.analyses.upload(file, this.studyDate(), this.kind().trim()));
    } catch (error) {
      this.error.set(this.errors.message(error));
    } finally {
      this.busy.set(false);
    }
  }
}
