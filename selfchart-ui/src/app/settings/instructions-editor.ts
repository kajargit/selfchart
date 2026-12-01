import { Component, computed, inject, input, linkedSignal, signal } from '@angular/core';
import { TranslatePipe } from '@ngx-translate/core';
import { ErrorMessages } from '../errors';
import { AssistantInstructions, SettingsService } from './settings.service';

export const INSTRUCTIONS_MAX_LENGTH = 5000;

@Component({
  selector: 'app-instructions-editor',
  imports: [TranslatePipe],
  templateUrl: './instructions-editor.html',
})
export class InstructionsEditor {
  readonly value = input.required<AssistantInstructions>();

  private readonly settings = inject(SettingsService);
  private readonly errors = inject(ErrorMessages);

  protected readonly maxLength = INSTRUCTIONS_MAX_LENGTH;
  protected readonly text = linkedSignal(() => this.value().instructions);
  protected readonly changed = computed(() => this.text().trim() !== this.value().instructions);
  protected readonly saving = signal(false);
  protected readonly confirmingReset = signal(false);
  protected readonly saved = signal(false);
  protected readonly error = signal<string | null>(null);

  protected edit(text: string): void {
    this.text.set(text);
    this.saved.set(false);
  }

  protected async save(): Promise<void> {
    await this.run(() => this.settings.saveInstructions(this.text().trim()));
  }

  protected async reset(): Promise<void> {
    this.confirmingReset.set(false);
    await this.run(() => this.settings.resetInstructions());
  }

  private async run(action: () => Promise<void>): Promise<void> {
    if (this.saving()) {
      return;
    }
    this.saving.set(true);
    this.error.set(null);
    try {
      await action();
      this.saved.set(true);
    } catch (error) {
      this.error.set(this.errors.message(error));
    } finally {
      this.saving.set(false);
    }
  }
}
