import { calendarDate } from '../local-time';
import { mondayOf } from './training-format';

const DAY_MS = 24 * 60 * 60 * 1000;
const MAX_WEEKLY_DAYS = 371;

export const WEEK_OPTIONS = [12, 26, 52] as const;
export const CALENDAR_OPTIONS = ['week:0', 'week:-1', 'month:0', 'month:-1'] as const;
export const RANGE = 'range';
export const DEFAULT_PERIOD = `weeks:${WEEK_OPTIONS[0]}`;

export type Unit = 'day' | 'week' | 'month';

export interface Bucket {
  start: Date;
  end: Date;
  unit: Unit;
}

export interface PeriodWindow {
  from: Date;
  to: Date;
  buckets: Bucket[];
}

export function addDays(date: Date, days: number): Date {
  const result = new Date(date);
  result.setDate(result.getDate() + days);
  return result;
}

function dayBuckets(first: Date, last: Date): Bucket[] {
  const buckets: Bucket[] = [];
  for (let start = first; start <= last; start = addDays(start, 1)) {
    buckets.push({ start, end: addDays(start, 1), unit: 'day' });
  }
  return buckets;
}

function weekBuckets(first: Date, last: Date): Bucket[] {
  const buckets: Bucket[] = [];
  for (let start = mondayOf(first); start <= last; start = addDays(start, 7)) {
    buckets.push({ start, end: addDays(start, 7), unit: 'week' });
  }
  return buckets;
}

function monthBuckets(first: Date, last: Date): Bucket[] {
  const buckets: Bucket[] = [];
  for (
    let start = new Date(first.getFullYear(), first.getMonth(), 1);
    start <= last;
    start = new Date(start.getFullYear(), start.getMonth() + 1, 1)
  ) {
    buckets.push({
      start,
      end: new Date(start.getFullYear(), start.getMonth() + 1, 1),
      unit: 'month',
    });
  }
  return buckets;
}

export function rangeIsValid(from: string, to: string): boolean {
  return Boolean(from && to && from <= to);
}

export function periodWindow(
  period: string,
  rangeFrom: string,
  rangeTo: string,
): PeriodWindow | null {
  const [kind, value] = period.split(':');
  if (kind === 'week') {
    const from = addDays(mondayOf(new Date()), 7 * Number(value));
    const to = addDays(from, 7);
    return { from, to, buckets: dayBuckets(from, addDays(to, -1)) };
  }
  if (kind === 'month') {
    const today = new Date();
    const from = new Date(today.getFullYear(), today.getMonth() + Number(value), 1);
    const to = new Date(from.getFullYear(), from.getMonth() + 1, 1);
    return { from, to, buckets: dayBuckets(from, addDays(to, -1)) };
  }
  if (kind === 'weeks') {
    const to = addDays(mondayOf(new Date()), 7);
    const from = addDays(to, -7 * Number(value));
    return { from, to, buckets: weekBuckets(from, addDays(to, -1)) };
  }
  if (kind === 'year') {
    const from = new Date(Number(value), 0, 1);
    const to = new Date(Number(value) + 1, 0, 1);
    return { from, to, buckets: monthBuckets(from, addDays(to, -1)) };
  }
  if (!rangeIsValid(rangeFrom, rangeTo)) {
    return null;
  }
  const from = calendarDate(rangeFrom);
  const last = calendarDate(rangeTo);
  const days = (last.getTime() - from.getTime()) / DAY_MS;
  const buckets = days <= MAX_WEEKLY_DAYS ? weekBuckets(from, last) : monthBuckets(from, last);
  return { from, to: addDays(last, 1), buckets };
}
