import { Component, computed, inject, input } from '@angular/core';
import { TranslatePipe, TranslateService } from '@ngx-translate/core';
import { HoursMinutesPipe, KilometersPipe } from './training-format';
import { PeriodWindow } from './training-period';
import { elapsedDays, goalWeeks, totals, WEEKLY_GOAL_MINUTES } from './training-stats';
import { Training } from './trainings.service';

const DAYS_PER_WEEK = 7;

@Component({
  selector: 'app-period-summary',
  imports: [HoursMinutesPipe, KilometersPipe, TranslatePipe],
  templateUrl: './period-summary.html',
  host: { class: 'block' },
})
export class PeriodSummary {
  readonly current = input.required<Training[]>();
  readonly previous = input.required<Training[]>();
  readonly window = input.required<PeriodWindow>();

  private readonly language = inject(TranslateService).currentLang;

  protected readonly goalMinutes = WEEKLY_GOAL_MINUTES;
  protected readonly now = computed(() => totals(this.current()));
  protected readonly before = computed(() => totals(this.previous()));
  protected readonly goal = computed(() => goalWeeks(this.current(), this.window()));

  protected readonly weeklySeconds = computed(() => {
    const days = elapsedDays(this.window());
    return days ? (this.now().seconds * DAYS_PER_WEEK) / days : 0;
  });

  protected change(current: number, previous: number): string | null {
    if (!previous) {
      return null;
    }
    const percent = Math.round(((current - previous) / previous) * 100);
    const sign = percent > 0 ? '+' : percent < 0 ? '−' : '±';
    return `${sign}${Math.abs(percent)}%`;
  }

  protected number(value: number): string {
    return new Intl.NumberFormat(this.language() ?? undefined, { maximumFractionDigits: 0 }).format(
      value,
    );
  }
}
