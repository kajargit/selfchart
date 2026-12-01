import {
  Component,
  computed,
  ElementRef,
  inject,
  input,
  linkedSignal,
  model,
  signal,
} from '@angular/core';
import { TranslatePipe, TranslateService } from '@ngx-translate/core';
import { calendarDate } from '../local-time';

const DISPLAY = /^(\d{1,2})\.(\d{1,2})\.(\d{4})$/;

function pad(value: number): string {
  return String(value).padStart(2, '0');
}

function iso(date: Date): string {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

export function displayDate(value: string): string {
  if (!value) {
    return '';
  }
  const [year, month, day] = value.split('-');
  return `${day}.${month}.${year}`;
}

export function parseDisplayDate(text: string): string | null {
  const match = DISPLAY.exec(text.trim());
  if (!match) {
    return null;
  }
  const [day, month, year] = match.slice(1).map(Number);
  const date = new Date(year, month - 1, day);
  if (date.getFullYear() !== year || date.getMonth() !== month - 1 || date.getDate() !== day) {
    return null;
  }
  return iso(date);
}

interface Day {
  value: string;
  label: number;
  inMonth: boolean;
  disabled: boolean;
  today: boolean;
}

@Component({
  selector: 'app-date-input',
  imports: [TranslatePipe],
  templateUrl: './date-input.html',
  host: {
    class: 'relative inline-block',
    '(document:click)': 'closeOnOutside($event)',
    '(keydown.escape)': 'open.set(false)',
  },
})
export class DateInput {
  readonly value = model('');
  readonly max = input<string | null>(null);
  readonly inputId = input<string | null>(null);
  readonly label = input<string | null>(null);
  readonly inputClass = input('');

  private readonly host = inject(ElementRef<HTMLElement>);
  private readonly language = inject(TranslateService).currentLang;

  protected readonly text = linkedSignal<string, string>({
    source: this.value,
    computation: (value, previous) =>
      previous && (parseDisplayDate(previous.value) ?? '') === value
        ? previous.value
        : displayDate(value),
  });
  protected readonly invalid = signal(false);
  protected readonly open = signal(false);
  protected readonly month = signal(new Date());

  protected readonly monthTitle = computed(() =>
    new Intl.DateTimeFormat(this.language() ?? undefined, {
      month: 'long',
      year: 'numeric',
    }).format(this.month()),
  );

  protected readonly weekdays = computed(() => {
    const format = new Intl.DateTimeFormat(this.language() ?? undefined, { weekday: 'narrow' });
    return Array.from({ length: 7 }, (_, index) => format.format(new Date(2024, 0, 1 + index)));
  });

  protected readonly days = computed<Day[]>(() => {
    const shown = this.month();
    const first = new Date(shown.getFullYear(), shown.getMonth(), 1);
    const start = new Date(first);
    start.setDate(1 - ((first.getDay() + 6) % 7));
    const today = iso(new Date());
    const max = this.max();
    return Array.from({ length: 42 }, (_, index) => {
      const date = new Date(start);
      date.setDate(start.getDate() + index);
      const value = iso(date);
      return {
        value,
        label: date.getDate(),
        inMonth: date.getMonth() === shown.getMonth(),
        disabled: !!max && value > max,
        today: value === today,
      };
    });
  });

  protected typed(text: string): void {
    this.text.set(text);
    if (!text.trim()) {
      this.invalid.set(false);
      this.value.set('');
      return;
    }
    const parsed = parseDisplayDate(text);
    const tooLate = !!parsed && !!this.max() && parsed > this.max()!;
    this.invalid.set(!parsed || tooLate);
    this.value.set(parsed && !tooLate ? parsed : '');
  }

  protected toggle(): void {
    if (!this.open()) {
      this.month.set(this.value() ? calendarDate(this.value()) : new Date());
    }
    this.open.update((open) => !open);
  }

  protected shiftMonth(step: number): void {
    const current = this.month();
    this.month.set(new Date(current.getFullYear(), current.getMonth() + step, 1));
  }

  protected pick(day: Day): void {
    if (day.disabled) {
      return;
    }
    this.invalid.set(false);
    this.value.set(day.value);
    this.text.set(displayDate(day.value));
    this.open.set(false);
  }

  protected closeOnOutside(event: MouseEvent): void {
    if (this.open() && !this.host.nativeElement.contains(event.target as Node)) {
      this.open.set(false);
    }
  }
}
