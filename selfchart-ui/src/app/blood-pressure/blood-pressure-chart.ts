import {
  afterNextRender,
  Component,
  computed,
  DestroyRef,
  ElementRef,
  inject,
  input,
  linkedSignal,
  signal,
} from '@angular/core';
import { TranslatePipe, TranslateService } from '@ngx-translate/core';
import { DateInput } from '../date-input/date-input';
import { calendarDate, todayIso, wallTime, WallTimePipe } from '../local-time';
import { Reading } from './blood-pressure.service';

const DAY_MS = 24 * 60 * 60 * 1000;
const MARGIN = { left: 44, right: 76, top: 30 };
const PRESSURE_HEIGHT = 220;
const PANEL_GAP = 44;
const PULSE_HEIGHT = 110;
const AXIS_HEIGHT = 28;
const PULSE_TOP = MARGIN.top + PRESSURE_HEIGHT + PANEL_GAP;
const HEIGHT = PULSE_TOP + PULSE_HEIGHT + AXIS_HEIGHT;
const NICE_STEPS = [5, 10, 20, 25, 50, 100];
const MAX_Y_TICKS = 6;
const X_TICKS = 6;
const MARKERS_MAX = 120;
const TOOLTIP_WIDTH = 190;

export const PERIODS = [7, 30, 90, null] as const;
export const RANGE = 'range';
export type Period = (typeof PERIODS)[number] | typeof RANGE;

interface Point {
  reading: Reading;
  time: number;
  x: number;
}

interface Scale {
  min: number;
  max: number;
  ticks: number[];
}

function scale(values: number[], padding: number): Scale {
  const low = Math.min(...values) - padding;
  const high = Math.max(...values) + padding;
  const step = NICE_STEPS.find((candidate) => (high - low) / candidate <= MAX_Y_TICKS) ?? 100;
  const min = Math.floor(low / step) * step;
  const max = Math.ceil(high / step) * step;
  const ticks = Array.from(
    { length: Math.round((max - min) / step) + 1 },
    (_, i) => min + i * step,
  );
  return { min, max, ticks };
}

function isoDaysAgo(days: number): string {
  const date = new Date();
  date.setDate(date.getDate() - days);
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
}

function linePath(points: { x: number; y: number }[]): string {
  return points
    .map((point, i) => `${i ? 'L' : 'M'}${point.x.toFixed(1)},${point.y.toFixed(1)}`)
    .join('');
}

@Component({
  selector: 'app-blood-pressure-chart',
  imports: [DateInput, TranslatePipe, WallTimePipe],
  templateUrl: './blood-pressure-chart.html',
  styles: `
    :host {
      --series-systolic: #257de0;
      --series-diastolic: #f47230;
      --series-pulse: #00b894;
    }
  `,
  host: { class: 'block' },
})
export class BloodPressureChart {
  readonly readings = input.required<Reading[]>();
  readonly initialPeriod = input<Period>(null);

  private readonly language = inject(TranslateService).currentLang;
  private readonly host = inject(ElementRef<HTMLElement>);

  protected readonly periods = PERIODS;
  protected readonly period = linkedSignal<Period>(() => this.initialPeriod());
  protected readonly rangeOption = RANGE;
  protected readonly rangeFrom = signal(isoDaysAgo(30));
  protected readonly rangeTo = signal(todayIso());
  protected readonly rangeInvalid = computed(
    () =>
      this.period() === RANGE &&
      (!this.rangeFrom() || !this.rangeTo() || this.rangeFrom() > this.rangeTo()),
  );
  private readonly rangeTimes = computed(() => {
    if (this.period() !== RANGE || this.rangeInvalid()) {
      return null;
    }
    const from = calendarDate(this.rangeFrom()).getTime();
    const to = calendarDate(this.rangeTo());
    to.setDate(to.getDate() + 1);
    return { from, to: to.getTime() };
  });
  protected readonly width = signal(800);
  protected readonly height = HEIGHT;
  protected readonly margin = MARGIN;
  protected readonly pulseTop = PULSE_TOP;
  protected readonly pressureBottom = MARGIN.top + PRESSURE_HEIGHT;
  protected readonly pulseBottom = PULSE_TOP + PULSE_HEIGHT;
  protected readonly hovered = signal<number | null>(null);

  protected readonly right = computed(() => this.width() - MARGIN.right);

  private readonly visible = computed(() => {
    const sorted = this.readings()
      .map((reading) => ({ reading, time: wallTime(reading.measured_at).getTime() }))
      .sort((a, b) => a.time - b.time);
    const period = this.period();
    if (period === RANGE) {
      const range = this.rangeTimes();
      return range ? sorted.filter((item) => item.time >= range.from && item.time < range.to) : [];
    }
    if (period === null || !sorted.length) {
      return sorted;
    }
    const from = sorted[sorted.length - 1].time - period * DAY_MS;
    return sorted.filter((item) => item.time >= from);
  });

  protected readonly hasPoints = computed(() => this.visible().length > 0);

  private readonly timeRange = computed(() => {
    const items = this.visible();
    const first = items[0]?.time ?? 0;
    const last = items[items.length - 1]?.time ?? 0;
    return first === last
      ? { from: first - DAY_MS / 2, to: last + DAY_MS / 2 }
      : { from: first, to: last };
  });

  protected readonly points = computed<Point[]>(() => {
    const { from, to } = this.timeRange();
    const span = this.right() - MARGIN.left;
    return this.visible().map(({ reading, time }) => ({
      reading,
      time,
      x: MARGIN.left + ((time - from) / (to - from)) * span,
    }));
  });

  protected readonly pressureScale = computed(() =>
    scale(
      this.points().flatMap((point) => [point.reading.systolic, point.reading.diastolic]),
      5,
    ),
  );
  protected readonly pulseScale = computed(() =>
    scale(
      this.points().map((point) => point.reading.pulse),
      3,
    ),
  );

  protected readonly showMarkers = computed(() => this.points().length <= MARKERS_MAX);

  protected readonly systolic = computed(() =>
    this.points().map((point) => ({
      x: point.x,
      y: this.pressureY(point.reading.systolic),
    })),
  );
  protected readonly diastolic = computed(() =>
    this.points().map((point) => ({
      x: point.x,
      y: this.pressureY(point.reading.diastolic),
    })),
  );
  protected readonly pulse = computed(() =>
    this.points().map((point) => ({ x: point.x, y: this.pulseY(point.reading.pulse) })),
  );

  protected readonly systolicPath = computed(() => linePath(this.systolic()));
  protected readonly diastolicPath = computed(() => linePath(this.diastolic()));
  protected readonly pulsePath = computed(() => linePath(this.pulse()));

  protected readonly xTicks = computed(() => {
    const { from, to } = this.timeRange();
    const span = this.right() - MARGIN.left;
    const format = new Intl.DateTimeFormat(this.language() ?? undefined, {
      day: 'numeric',
      month: 'short',
    });
    const step = Math.max(DAY_MS, Math.ceil((to - from) / X_TICKS / DAY_MS) * DAY_MS);
    const start = new Date(from);
    start.setHours(0, 0, 0, 0);
    const ticks = [];
    for (let time = start.getTime() + DAY_MS; time <= to; time += step) {
      ticks.push({
        x: MARGIN.left + ((time - from) / (to - from)) * span,
        label: format.format(time),
      });
    }
    return ticks;
  });

  protected readonly active = computed(() => {
    const index = this.hovered();
    return index === null ? null : (this.points()[index] ?? null);
  });

  protected readonly tooltipLeft = computed(() => {
    const point = this.active();
    if (!point) {
      return 0;
    }
    const left = point.x + 12;
    return left + TOOLTIP_WIDTH > this.width() ? point.x - 12 - TOOLTIP_WIDTH : left;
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

  protected pressureY(value: number): number {
    const { min, max } = this.pressureScale();
    return MARGIN.top + PRESSURE_HEIGHT - ((value - min) / (max - min)) * PRESSURE_HEIGHT;
  }

  protected pulseY(value: number): number {
    const { min, max } = this.pulseScale();
    return PULSE_TOP + PULSE_HEIGHT - ((value - min) / (max - min)) * PULSE_HEIGHT;
  }

  protected hover(event: PointerEvent): void {
    const svg = event.currentTarget as SVGElement;
    const x = event.clientX - svg.getBoundingClientRect().left;
    const points = this.points();
    let nearest = 0;
    points.forEach((point, index) => {
      if (Math.abs(point.x - x) < Math.abs(points[nearest].x - x)) {
        nearest = index;
      }
    });
    this.hovered.set(points.length ? nearest : null);
  }
}
