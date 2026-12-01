import { inject, Pipe, PipeTransform } from '@angular/core';
import { TranslateService } from '@ngx-translate/core';

const HAS_TIME_ZONE = /(Z|[+-]\d{2}:?\d{2})$/;

export function serverTime(value: string): Date {
  return new Date(HAS_TIME_ZONE.test(value) ? value : `${value}Z`);
}

export function calendarDate(value: string): Date {
  const [year, month, day] = value.split('-').map(Number);
  return new Date(year, month - 1, day);
}

function pad(value: number): string {
  return String(Math.abs(value)).padStart(2, '0');
}

function isoDate(value: Date): string {
  return `${value.getFullYear()}-${pad(value.getMonth() + 1)}-${pad(value.getDate())}`;
}

export function todayIso(): string {
  return isoDate(new Date());
}

export function wallTime(value: string): Date {
  const [day, time = '00:00'] = value.split('T');
  const [hours, minutes] = time.split(':').map(Number);
  const date = calendarDate(day);
  date.setHours(hours, minutes);
  return date;
}

export function dateTimeInput(value: Date): string {
  return `${isoDate(value)}T${pad(value.getHours())}:${pad(value.getMinutes())}`;
}

export function withLocalOffset(input: string): string {
  const offset = -wallTime(input).getTimezoneOffset();
  const sign = offset < 0 ? '-' : '+';
  return `${input}:00${sign}${pad(Math.trunc(offset / 60))}:${pad(offset % 60)}`;
}

function sameDay(a: Date, b: Date): boolean {
  return a.toDateString() === b.toDateString();
}

@Pipe({ name: 'localTime', pure: false })
export class LocalTimePipe implements PipeTransform {
  private readonly language = inject(TranslateService).currentLang;

  transform(value: string | null | undefined, style: 'full' | 'compact' = 'full'): string {
    if (!value) {
      return '';
    }
    const time = serverTime(value);
    const locale = this.language() ?? undefined;
    if (style === 'compact') {
      return sameDay(time, new Date())
        ? new Intl.DateTimeFormat(locale, { timeStyle: 'short' }).format(time)
        : new Intl.DateTimeFormat(locale, { dateStyle: 'short' }).format(time);
    }
    return new Intl.DateTimeFormat(locale, { dateStyle: 'medium', timeStyle: 'short' }).format(
      time,
    );
  }
}

const PERIOD_SEPARATOR = '/';

@Pipe({ name: 'datePeriod', pure: false })
export class DatePeriodPipe implements PipeTransform {
  private readonly language = inject(TranslateService).currentLang;

  transform(value: string): string {
    const [from, to] = value.split(PERIOD_SEPARATOR).map(calendarDate);
    const format = new Intl.DateTimeFormat(this.language() ?? undefined, { dateStyle: 'medium' });
    return from.getTime() === to.getTime() ? format.format(from) : format.formatRange(from, to);
  }
}

@Pipe({ name: 'wallTime', pure: false })
export class WallTimePipe implements PipeTransform {
  private readonly language = inject(TranslateService).currentLang;

  transform(value: string): string {
    return new Intl.DateTimeFormat(this.language() ?? undefined, {
      dateStyle: 'medium',
      timeStyle: 'short',
    }).format(wallTime(value));
  }
}

@Pipe({ name: 'localDate', pure: false })
export class LocalDatePipe implements PipeTransform {
  private readonly language = inject(TranslateService).currentLang;

  transform(value: string | null | undefined): string {
    if (!value) {
      return '';
    }
    return new Intl.DateTimeFormat(this.language() ?? undefined, { dateStyle: 'medium' }).format(
      calendarDate(value),
    );
  }
}
