import { Component, computed, inject, input } from '@angular/core';
import { TranslatePipe, TranslateService } from '@ngx-translate/core';
import { mondayOf } from './training-format';
import { addDays, PeriodWindow } from './training-period';
import { dailySeconds, dayKey, daysBetween, streaks, tomorrow } from './training-stats';
import { Training } from './trainings.service';

const CELL = 12;
const GAP = 3;
const STEP = CELL + GAP;
const LEFT = 28;
const TOP = 18;
const MAX_DAYS = 371;
const LEVELS = [
  { minutes: 90, color: '#0e3d7e' },
  { minutes: 60, color: '#1b64be' },
  { minutes: 30, color: '#338ced' },
  { minutes: 0, color: '#84b9f3' },
];
const EMPTY = '#e2e8f0';
const FUTURE = '#f8fafc';

interface Cell {
  x: number;
  y: number;
  color: string;
  title: string;
}

@Component({
  selector: 'app-activity-calendar',
  imports: [TranslatePipe],
  templateUrl: './activity-calendar.html',
  host: { class: 'block' },
})
export class ActivityCalendar {
  readonly trainings = input.required<Training[]>();
  readonly history = input.required<Training[]>();
  readonly window = input.required<PeriodWindow>();

  private readonly translate = inject(TranslateService);
  private readonly language = this.translate.currentLang;

  protected readonly cellSize = CELL;
  protected readonly top = TOP;
  protected readonly legend = [EMPTY, ...[...LEVELS].reverse().map((level) => level.color)];

  protected readonly tooLong = computed(
    () => daysBetween(this.window().from, this.window().to) > MAX_DAYS,
  );

  private readonly firstMonday = computed(() => mondayOf(this.window().from));

  protected readonly weekCount = computed(() =>
    Math.ceil(daysBetween(this.firstMonday(), this.window().to) / 7),
  );

  protected readonly width = computed(() => LEFT + this.weekCount() * STEP);
  protected readonly height = TOP + 7 * STEP;

  protected readonly cells = computed<Cell[]>(() => {
    const { from, to } = this.window();
    const days = dailySeconds(this.trainings());
    const limit = tomorrow();
    const locale = this.language() ?? undefined;
    const format = new Intl.DateTimeFormat(locale, { dateStyle: 'medium' });
    const cells: Cell[] = [];
    for (let day = from; day < to; day = addDays(day, 1)) {
      const offset = daysBetween(this.firstMonday(), day);
      const total = days.get(dayKey(day));
      const minutes = (total?.seconds ?? 0) / 60;
      const color =
        day >= limit
          ? FUTURE
          : total
            ? (LEVELS.find((level) => minutes >= level.minutes) ?? LEVELS[LEVELS.length - 1]).color
            : EMPTY;
      const detail = total
        ? this.translate.instant('trainings.calendar.day', {
            minutes: Math.round(minutes),
            count: total.count,
          })
        : this.translate.instant('trainings.calendar.rest');
      cells.push({
        x: LEFT + Math.floor(offset / 7) * STEP,
        y: TOP + (offset % 7) * STEP,
        color,
        title: `${format.format(day)} – ${detail}`,
      });
    }
    return cells;
  });

  protected readonly monthLabels = computed(() => {
    const { from, to } = this.window();
    const format = new Intl.DateTimeFormat(this.language() ?? undefined, { month: 'short' });
    const labels: { x: number; label: string }[] = [];
    for (
      let month = new Date(from.getFullYear(), from.getMonth(), 1);
      month < to;
      month = new Date(month.getFullYear(), month.getMonth() + 1, 1)
    ) {
      const day = month < from ? from : month;
      labels.push({
        x: LEFT + Math.floor(daysBetween(this.firstMonday(), day) / 7) * STEP,
        label: format.format(month),
      });
    }
    return labels;
  });

  protected readonly weekdayLabels = computed(() => {
    const format = new Intl.DateTimeFormat(this.language() ?? undefined, { weekday: 'narrow' });
    const monday = mondayOf(new Date());
    return [0, 2, 4].map((offset) => ({
      y: TOP + offset * STEP + CELL - 2,
      label: format.format(addDays(monday, offset)),
    }));
  });

  protected readonly activeDays = computed(() => {
    const days = dailySeconds(this.trainings()).size;
    const elapsed = Math.max(
      1,
      daysBetween(
        this.window().from,
        this.window().to < tomorrow() ? this.window().to : tomorrow(),
      ),
    );
    return { days, perWeek: (days * 7) / elapsed };
  });

  protected readonly streaks = computed(() => streaks(this.history()));

  protected decimal(value: number): string {
    return new Intl.NumberFormat(this.language() ?? undefined, { maximumFractionDigits: 1 }).format(
      value,
    );
  }
}
