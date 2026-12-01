import {
  afterNextRender,
  Component,
  computed,
  DestroyRef,
  ElementRef,
  inject,
  input,
  signal,
} from '@angular/core';
import { TranslatePipe, TranslateService } from '@ngx-translate/core';
import { wallTime } from '../local-time';
import { ActivityTypePipe, formatDuration } from './training-format';
import { addDays, Bucket, PeriodWindow } from './training-period';
import { OTHER_SERIES, Series } from './training-series';
import { WEEKLY_GOAL_MINUTES } from './training-stats';
import { Training } from './trainings.service';

const MARGIN = { left: 44, right: 12, top: 30, bottom: 28 };
const PLOT_HEIGHT = 220;
const HEIGHT = MARGIN.top + PLOT_HEIGHT + MARGIN.bottom;
const BAR_SHARE = 0.65;
const SEGMENT_GAP = 2;
const CORNER = 4;
const MAX_Y_TICKS = 5;
const MAX_X_LABELS = 8;
const TOOLTIP_WIDTH = 200;
const NICE_STEPS = [0.5, 1, 2, 2.5, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000];

export const METRICS = ['duration', 'distance', 'calories'] as const;
export type Metric = (typeof METRICS)[number];

interface Segment {
  series: Series;
  value: number;
  y: number;
  height: number;
  top: boolean;
}

interface Bar {
  bucket: Bucket;
  values: number[];
  total: number;
  x: number;
  center: number;
  segments: Segment[];
}

function metricValue(training: Training, metric: Metric): number {
  if (metric === 'duration') {
    return training.duration_seconds / 3600;
  }
  if (metric === 'distance') {
    return (training.distance_m ?? 0) / 1000;
  }
  return training.calories ?? 0;
}

function topRounded(x: number, y: number, width: number, height: number): string {
  const r = Math.min(CORNER, width / 2, height);
  return [
    `M${x},${y + height}`,
    `V${y + r}`,
    `Q${x},${y} ${x + r},${y}`,
    `H${x + width - r}`,
    `Q${x + width},${y} ${x + width},${y + r}`,
    `V${y + height}`,
    'Z',
  ].join('');
}

@Component({
  selector: 'app-volume-chart',
  imports: [ActivityTypePipe, TranslatePipe],
  templateUrl: './volume-chart.html',
  host: { class: 'block' },
})
export class VolumeChart {
  readonly trainings = input.required<Training[]>();
  readonly window = input.required<PeriodWindow>();
  readonly series = input.required<Series[]>();

  private readonly language = inject(TranslateService).currentLang;
  private readonly host = inject(ElementRef<HTMLElement>);

  protected readonly metrics = METRICS;
  protected readonly other = OTHER_SERIES;
  protected readonly metric = signal<Metric>('duration');
  protected readonly width = signal(800);
  protected readonly height = HEIGHT;
  protected readonly margin = MARGIN;
  protected readonly baseline = MARGIN.top + PLOT_HEIGHT;
  protected readonly hovered = signal<number | null>(null);
  protected readonly topRounded = topRounded;

  protected readonly right = computed(() => this.width() - MARGIN.right);

  private readonly totals = computed(() => {
    const series = this.series();
    const index = new Map(series.map((item, position) => [item.key, position]));
    const otherIndex = index.get(OTHER_SERIES);
    const { from, to, buckets } = this.window();
    const values = buckets.map(() => series.map(() => 0));
    for (const training of this.trainings()) {
      const time = wallTime(training.started_at);
      if (time < from || time >= to) {
        continue;
      }
      const bucket = buckets.findIndex((item) => time >= item.start && time < item.end);
      const position = index.get(training.activity_type) ?? otherIndex;
      if (bucket >= 0 && position !== undefined) {
        values[bucket][position] += metricValue(training, this.metric());
      }
    }
    return values;
  });

  protected readonly goal = computed(() =>
    this.metric() === 'duration' && this.window().buckets[0]?.unit === 'week'
      ? WEEKLY_GOAL_MINUTES / 60
      : null,
  );

  protected readonly goalMinutes = WEEKLY_GOAL_MINUTES;

  protected readonly scale = computed(() => {
    const highest = Math.max(
      this.goal() ?? 0,
      ...this.totals().map((bucket) => bucket.reduce((a, b) => a + b, 0)),
    );
    const step = NICE_STEPS.find((candidate) => highest / candidate <= MAX_Y_TICKS) ?? 10000;
    const max = Math.max(step, Math.ceil(highest / step) * step);
    const ticks = Array.from({ length: Math.round(max / step) + 1 }, (_, i) => i * step);
    return { max, ticks };
  });

  private readonly band = computed(
    () => (this.right() - MARGIN.left) / Math.max(1, this.window().buckets.length),
  );

  protected readonly barWidth = computed(() => this.band() * BAR_SHARE);

  protected readonly bars = computed<Bar[]>(() => {
    const buckets = this.window().buckets;
    const band = this.band();
    const barWidth = this.barWidth();
    const series = this.series();
    return this.totals().map((values, index) => {
      const x = MARGIN.left + index * band + (band - barWidth) / 2;
      let cursor = this.baseline;
      const visible = values
        .map((value, position) => ({ value, series: series[position] }))
        .filter((item) => item.value > 0);
      const segments = visible.map((item, position) => {
        const full = this.y(0) - this.y(item.value);
        const height = Math.max(0, full - (position ? SEGMENT_GAP : 0));
        cursor -= full;
        return {
          series: item.series,
          value: item.value,
          y: cursor,
          height,
          top: position === visible.length - 1,
        };
      });
      return {
        bucket: buckets[index],
        values,
        total: values.reduce((a, b) => a + b, 0),
        x,
        center: x + barWidth / 2,
        segments,
      };
    });
  });

  protected readonly xLabels = computed(() => {
    const bars = this.bars();
    const multiYear =
      bars.length > 0 &&
      bars[0].bucket.start.getFullYear() !== bars[bars.length - 1].bucket.start.getFullYear();
    const locale = this.language() ?? undefined;
    const day = new Intl.DateTimeFormat(
      locale,
      bars.length <= 7 ? { weekday: 'short', day: 'numeric' } : { day: 'numeric', month: 'short' },
    );
    const week = new Intl.DateTimeFormat(locale, { day: 'numeric', month: 'short' });
    const formats = {
      day,
      week,
      month: new Intl.DateTimeFormat(
        locale,
        multiYear ? { month: 'short', year: '2-digit' } : { month: 'short' },
      ),
    };
    const every = Math.ceil(bars.length / MAX_X_LABELS);
    return bars
      .filter((_, index) => (bars.length - 1 - index) % every === 0)
      .map((bar) => ({
        x: bar.center,
        label: formats[bar.bucket.unit].format(bar.bucket.start),
      }));
  });

  protected readonly active = computed(() => {
    const index = this.hovered();
    return index === null ? null : (this.bars()[index] ?? null);
  });

  protected readonly tooltipLeft = computed(() => {
    const bar = this.active();
    if (!bar) {
      return 0;
    }
    const left = bar.center + 16;
    return left + TOOLTIP_WIDTH > this.width() ? bar.center - 16 - TOOLTIP_WIDTH : left;
  });

  constructor() {
    const destroyRef = inject(DestroyRef);
    afterNextRender(() => {
      const element: HTMLElement = this.host.nativeElement;
      const observer = new ResizeObserver(([entry]) => this.width.set(entry.contentRect.width));
      observer.observe(element);
      destroyRef.onDestroy(() => observer.disconnect());
    });
  }

  protected y(value: number): number {
    return this.baseline - (value / this.scale().max) * PLOT_HEIGHT;
  }

  protected format(value: number): string {
    if (this.metric() === 'duration') {
      return formatDuration(value * 3600);
    }
    const locale = this.language() ?? undefined;
    if (this.metric() === 'calories') {
      return `${new Intl.NumberFormat(locale, { maximumFractionDigits: 0 }).format(value)} kcal`;
    }
    return `${new Intl.NumberFormat(locale, { maximumFractionDigits: 1 }).format(value)} km`;
  }

  protected tickLabel(value: number): string {
    return new Intl.NumberFormat(this.language() ?? undefined, { maximumFractionDigits: 1 }).format(
      value,
    );
  }

  protected bucketLabel(bucket: Bucket): string {
    const locale = this.language() ?? undefined;
    if (bucket.unit === 'day') {
      return new Intl.DateTimeFormat(locale, { dateStyle: 'full' }).format(bucket.start);
    }
    if (bucket.unit === 'month') {
      return new Intl.DateTimeFormat(locale, { month: 'long', year: 'numeric' }).format(
        bucket.start,
      );
    }
    return new Intl.DateTimeFormat(locale, { day: 'numeric', month: 'short' }).formatRange(
      bucket.start,
      addDays(bucket.end, -1),
    );
  }

  protected hover(event: PointerEvent): void {
    const svg = event.currentTarget as SVGElement;
    const x = event.clientX - svg.getBoundingClientRect().left;
    const index = Math.floor((x - MARGIN.left) / this.band());
    this.hovered.set(index >= 0 && index < this.bars().length ? index : null);
  }
}
