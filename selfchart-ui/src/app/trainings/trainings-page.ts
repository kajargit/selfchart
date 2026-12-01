import { DecimalPipe } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { TranslatePipe, TranslateService } from '@ngx-translate/core';
import { DateInput } from '../date-input/date-input';
import { ErrorMessages } from '../errors';
import { todayIso, wallTime, WallTimePipe } from '../local-time';
import { ActivityTypePipe, DurationPipe, KilometersPipe, SpeedPipe } from './training-format';
import {
  CALENDAR_OPTIONS,
  DEFAULT_PERIOD,
  periodWindow,
  RANGE,
  WEEK_OPTIONS,
} from './training-period';
import { OTHER_SERIES, seriesKey, trainingSeries } from './training-series';
import { inRange, previousRange } from './training-stats';
import { ActivityCalendar } from './activity-calendar';
import { PeriodSummary } from './period-summary';
import { TrainingsService } from './trainings.service';
import { VolumeChart } from './volume-chart';

const PAGE_SIZE = 50;

@Component({
  selector: 'app-trainings-page',
  imports: [
    ActivityCalendar,
    ActivityTypePipe,
    DateInput,
    DecimalPipe,
    DurationPipe,
    KilometersPipe,
    PeriodSummary,
    SpeedPipe,
    TranslatePipe,
    VolumeChart,
    WallTimePipe,
  ],
  templateUrl: './trainings-page.html',
  host: { class: 'block h-full overflow-y-auto' },
})
export class TrainingsPage {
  private readonly trainings = inject(TrainingsService);
  private readonly translate = inject(TranslateService);
  private readonly errors = inject(ErrorMessages);

  protected readonly list = this.trainings.list;
  protected readonly weekOptions = WEEK_OPTIONS;
  protected readonly calendarOptions = CALENDAR_OPTIONS;
  protected readonly rangeOption = RANGE;
  protected readonly period = signal(DEFAULT_PERIOD);
  protected readonly rangeFrom = signal(`${new Date().getFullYear()}-01-01`);
  protected readonly rangeTo = signal(todayIso());
  protected readonly syncing = signal(false);
  protected readonly message = signal<string | null>(null);
  protected readonly error = signal<string | null>(null);
  protected readonly shown = signal(PAGE_SIZE);
  protected readonly hidden = signal<ReadonlySet<string>>(new Set());
  protected readonly other = OTHER_SERIES;

  protected readonly years = computed(() =>
    [
      ...new Set(
        (this.list.value() ?? []).map((training) => wallTime(training.started_at).getFullYear()),
      ),
    ].sort((a, b) => b - a),
  );

  protected readonly series = computed(() => trainingSeries(this.list.value() ?? []));

  protected readonly shownSeries = computed(() =>
    this.series().filter((item) => !this.hidden().has(item.key)),
  );

  protected readonly window = computed(() =>
    periodWindow(this.period(), this.rangeFrom(), this.rangeTo()),
  );

  protected readonly selected = computed(() => {
    const series = this.series();
    const hidden = this.hidden();
    return (this.list.value() ?? []).filter(
      (training) => !hidden.has(seriesKey(training.activity_type, series)),
    );
  });

  protected readonly inPeriod = computed(() => {
    const window = this.window();
    return window ? inRange(this.selected(), window) : [];
  });

  protected readonly previousPeriod = computed(() => {
    const window = this.window();
    return window ? inRange(this.selected(), previousRange(this.period(), window)) : [];
  });

  protected readonly visible = computed(() => this.inPeriod().slice(0, this.shown()));
  protected readonly hasMore = computed(() => this.inPeriod().length > this.shown());

  constructor() {
    this.list.reload();
  }

  protected choosePeriod(value: string): void {
    this.period.set(value);
    this.shown.set(PAGE_SIZE);
  }

  protected chooseRange(from: string, to: string): void {
    this.rangeFrom.set(from);
    this.rangeTo.set(to);
    this.shown.set(PAGE_SIZE);
  }

  protected toggleSeries(key: string): void {
    this.hidden.update((current) => {
      const next = new Set(current);
      if (!next.delete(key)) {
        next.add(key);
      }
      return next;
    });
    this.shown.set(PAGE_SIZE);
  }

  protected showMore(): void {
    this.shown.update((count) => count + PAGE_SIZE);
  }

  protected async sync(): Promise<void> {
    if (this.syncing()) {
      return;
    }
    this.syncing.set(true);
    this.message.set(null);
    this.error.set(null);
    try {
      const result = await this.trainings.sync();
      this.message.set(
        this.translate.instant(result.imported ? 'trainings.imported' : 'trainings.nothingNew', {
          count: result.imported,
        }),
      );
    } catch (error) {
      this.error.set(this.errors.message(error));
    } finally {
      this.syncing.set(false);
    }
  }
}
