import { Training } from './trainings.service';

const COLORS = ['#257de0', '#f47230', '#00b894', '#f2a600'];
const OTHER_COLOR = '#94a3b8';

export const OTHER_SERIES = '*other';

export interface Series {
  key: string;
  color: string;
}

export function trainingSeries(trainings: Training[]): Series[] {
  const totals = new Map<string, number>();
  for (const training of trainings) {
    totals.set(
      training.activity_type,
      (totals.get(training.activity_type) ?? 0) + training.duration_seconds,
    );
  }
  const ranked = [...totals.entries()].sort((a, b) => b[1] - a[1]).map(([key]) => key);
  const series = ranked
    .slice(0, COLORS.length)
    .map((key, index) => ({ key, color: COLORS[index] }));
  return ranked.length > COLORS.length
    ? [...series, { key: OTHER_SERIES, color: OTHER_COLOR }]
    : series;
}

export function seriesKey(activityType: string, series: Series[]): string {
  return series.some((item) => item.key === activityType) ? activityType : OTHER_SERIES;
}
