import { wallTime } from '../local-time';
import { mondayOf } from './training-format';
import { addDays, PeriodWindow } from './training-period';
import { Training } from './trainings.service';

const DAY_MS = 24 * 60 * 60 * 1000;

export const WEEKLY_GOAL_MINUTES = 150;

export interface Totals {
  count: number;
  seconds: number;
  meters: number;
  calories: number;
}

export interface DateRange {
  from: Date;
  to: Date;
}

export interface GoalWeeks {
  reached: number;
  total: number;
}

export interface Streaks {
  current: number;
  longest: number;
}

export function dayKey(date: Date): string {
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${date.getFullYear()}-${month}-${day}`;
}

export function daysBetween(from: Date, to: Date): number {
  return Math.round((to.getTime() - from.getTime()) / DAY_MS);
}

export function tomorrow(): Date {
  const today = new Date();
  return new Date(today.getFullYear(), today.getMonth(), today.getDate() + 1);
}

export function elapsedEnd(window: PeriodWindow): Date {
  const limit = tomorrow();
  return window.to < limit ? window.to : limit;
}

export function elapsedDays(window: PeriodWindow): number {
  return Math.max(0, daysBetween(window.from, elapsedEnd(window)));
}

export function totals(trainings: Training[]): Totals {
  return trainings.reduce(
    (sum, training) => ({
      count: sum.count + 1,
      seconds: sum.seconds + training.duration_seconds,
      meters: sum.meters + (training.distance_m ?? 0),
      calories: sum.calories + (training.calories ?? 0),
    }),
    { count: 0, seconds: 0, meters: 0, calories: 0 },
  );
}

export function previousRange(period: string, window: PeriodWindow): DateRange {
  const [kind] = period.split(':');
  const from = window.from;
  let previousFrom: Date;
  if (kind === 'year') {
    previousFrom = new Date(from.getFullYear() - 1, 0, 1);
  } else if (kind === 'month') {
    previousFrom = new Date(from.getFullYear(), from.getMonth() - 1, 1);
  } else {
    previousFrom = addDays(from, -daysBetween(from, window.to));
  }
  return { from: previousFrom, to: addDays(previousFrom, elapsedDays(window)) };
}

export function inRange(trainings: Training[], range: DateRange): Training[] {
  return trainings.filter((training) => {
    const time = wallTime(training.started_at);
    return time >= range.from && time < range.to;
  });
}

export function goalWeeks(trainings: Training[], window: PeriodWindow): GoalWeeks {
  const end = elapsedEnd(window);
  const limit = tomorrow();
  let reached = 0;
  let total = 0;
  for (let start = mondayOf(window.from); start < end; start = addDays(start, 7)) {
    const weekEnd = addDays(start, 7);
    const range = {
      from: start < window.from ? window.from : start,
      to: weekEnd < end ? weekEnd : end,
    };
    const minutes = totals(inRange(trainings, range)).seconds / 60;
    const met = minutes >= WEEKLY_GOAL_MINUTES;
    if (weekEnd <= limit || met) {
      total += 1;
      reached += met ? 1 : 0;
    }
  }
  return { reached, total };
}

export function streaks(trainings: Training[]): Streaks {
  const weeks = new Set(
    trainings.map((training) => dayKey(mondayOf(wallTime(training.started_at)))),
  );
  const sorted = [...weeks].sort();
  let longest = 0;
  let run = 0;
  let previous: Date | null = null;
  for (const key of sorted) {
    const [year, month, day] = key.split('-').map(Number);
    const monday = new Date(year, month - 1, day);
    run = previous && daysBetween(previous, monday) === 7 ? run + 1 : 1;
    longest = Math.max(longest, run);
    previous = monday;
  }
  let current = 0;
  let week = mondayOf(new Date());
  if (!weeks.has(dayKey(week))) {
    week = addDays(week, -7);
  }
  while (weeks.has(dayKey(week))) {
    current += 1;
    week = addDays(week, -7);
  }
  return { current, longest };
}

export function dailySeconds(
  trainings: Training[],
): Map<string, { seconds: number; count: number }> {
  const days = new Map<string, { seconds: number; count: number }>();
  for (const training of trainings) {
    const key = dayKey(wallTime(training.started_at));
    const day = days.get(key) ?? { seconds: 0, count: 0 };
    days.set(key, { seconds: day.seconds + training.duration_seconds, count: day.count + 1 });
  }
  return days;
}
