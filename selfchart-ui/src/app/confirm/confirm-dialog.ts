import { Component, effect, ElementRef, inject, viewChild } from '@angular/core';
import { TranslatePipe } from '@ngx-translate/core';
import { ConfirmService } from './confirm.service';

@Component({
  selector: 'app-confirm-dialog',
  imports: [TranslatePipe],
  template: `
    <dialog
      #dialog
      (cancel)="$event.preventDefault(); confirm.answer(false)"
      (click)="closeOnBackdrop($event)"
      aria-labelledby="confirm-title"
      aria-describedby="confirm-message"
      class="m-auto w-[min(420px,calc(100vw-2rem))] rounded-xl border border-slate-200 bg-white p-0 text-slate-900 shadow-xl backdrop:bg-slate-900/40"
    >
      @if (confirm.pending(); as request) {
        <div class="flex flex-col gap-3 p-5">
          <h2 id="confirm-title" class="text-base font-semibold">{{ request.title }}</h2>
          <p id="confirm-message" class="text-sm leading-relaxed text-slate-600">
            {{ request.message }}
          </p>
          <div class="mt-2 flex justify-end gap-2">
            <button
              type="button"
              (click)="confirm.answer(false)"
              class="h-9 rounded-md border border-slate-300 px-3.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              {{ 'common.cancel' | translate }}
            </button>
            <button
              type="button"
              (click)="confirm.answer(true)"
              class="h-9 rounded-md bg-red-600 px-3.5 text-sm font-medium text-white hover:bg-red-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-red-600"
            >
              {{ request.confirmLabel }}
            </button>
          </div>
        </div>
      }
    </dialog>
  `,
})
export class ConfirmDialog {
  protected readonly confirm = inject(ConfirmService);
  private readonly dialog = viewChild.required<ElementRef<HTMLDialogElement>>('dialog');

  constructor() {
    effect(() => {
      const element = this.dialog().nativeElement;
      if (this.confirm.pending()) {
        if (!element.open) {
          element.showModal();
        }
      } else if (element.open) {
        element.close();
      }
    });
  }

  protected closeOnBackdrop(event: MouseEvent): void {
    if (event.target === this.dialog().nativeElement) {
      this.confirm.answer(false);
    }
  }
}
