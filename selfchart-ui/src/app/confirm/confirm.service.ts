import { inject, Injectable, signal } from '@angular/core';
import { TranslateService } from '@ngx-translate/core';

export interface ConfirmRequest {
  title: string;
  message: string;
  confirmLabel: string;
}

interface PendingConfirm extends ConfirmRequest {
  resolve: (confirmed: boolean) => void;
}

@Injectable({ providedIn: 'root' })
export class ConfirmService {
  private readonly translate = inject(TranslateService);
  private readonly current = signal<PendingConfirm | null>(null);

  readonly pending = this.current.asReadonly();

  ask(request: ConfirmRequest): Promise<boolean> {
    this.current()?.resolve(false);
    return new Promise((resolve) => this.current.set({ ...request, resolve }));
  }

  confirmDelete(message: string): Promise<boolean> {
    return this.ask({
      title: this.translate.instant('common.deleteTitle'),
      message,
      confirmLabel: this.translate.instant('common.delete'),
    });
  }

  answer(confirmed: boolean): void {
    const pending = this.current();
    if (!pending) {
      return;
    }
    this.current.set(null);
    pending.resolve(confirmed);
  }
}
