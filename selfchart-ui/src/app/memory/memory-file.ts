import { Component, inject, input, linkedSignal, signal } from '@angular/core';
import { Router } from '@angular/router';
import { TranslatePipe, TranslateService } from '@ngx-translate/core';
import { ConfirmService } from '../confirm/confirm.service';
import { ErrorMessages } from '../errors';
import { LocalTimePipe } from '../local-time';
import { MarkdownPipe } from '../markdown.pipe';
import { MEMORY_FILE_MAX_LENGTH, MemoryService } from './memory.service';

@Component({
  selector: 'app-memory-file',
  imports: [LocalTimePipe, MarkdownPipe, TranslatePipe],
  templateUrl: './memory-file.html',
  host: { class: 'flex h-full flex-col' },
})
export class MemoryFileView {
  readonly name = input.required<string>();

  private readonly confirm = inject(ConfirmService);
  private readonly memory = inject(MemoryService);
  private readonly router = inject(Router);
  private readonly errors = inject(ErrorMessages);
  private readonly translate = inject(TranslateService);

  protected readonly maxLength = MEMORY_FILE_MAX_LENGTH;
  protected readonly file = this.memory.file(this.name);
  protected readonly editing = linkedSignal({ source: this.name, computation: () => false });
  protected readonly draft = signal('');
  protected readonly saving = signal(false);
  protected readonly error = linkedSignal<string, string | null>({
    source: this.name,
    computation: () => null,
  });

  protected edit(content: string): void {
    this.draft.set(content);
    this.error.set(null);
    this.editing.set(true);
  }

  protected async save(): Promise<void> {
    if (this.saving()) {
      return;
    }
    this.saving.set(true);
    this.error.set(null);
    try {
      await this.memory.save(this.name(), this.draft());
      this.file.reload();
      this.editing.set(false);
    } catch (error) {
      this.error.set(this.errors.message(error));
    } finally {
      this.saving.set(false);
    }
  }

  protected async remove(): Promise<void> {
    const question = this.translate.instant('memory.deleteConfirm', { name: this.name() });
    if (!(await this.confirm.confirmDelete(question))) {
      return;
    }
    try {
      await this.memory.delete(this.name());
      void this.router.navigate(['/memory']);
    } catch (error) {
      this.error.set(this.errors.message(error));
    }
  }
}
