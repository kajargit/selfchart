import { inject, Pipe, PipeTransform } from '@angular/core';
import { TranslateService } from '@ngx-translate/core';

const PACE_TYPES = ['running', 'walking', 'hiking'];

function pad(value: number): string {
  return String(value).padStart(2, '0');
}

export function mondayOf(date: Date): Date {
  const monday = new Date(date);
  monday.setHours(0, 0, 0, 0);
  monday.setDate(monday.getDate() - ((monday.getDay() + 6) % 7));
  return monday;
}

export function formatDuration(seconds: number): string {
  const total = Math.round(seconds);
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const rest = total % 60;
  return hours ? `${hours}:${pad(minutes)}:${pad(rest)}` : `${minutes}:${pad(rest)}`;
}

export function usesPace(activityType: string): boolean {
  return PACE_TYPES.some((type) => activityType.includes(type));
}

export function humanize(activityType: string): string {
  const text = activityType.replaceAll('_', ' ');
  return text.charAt(0).toUpperCase() + text.slice(1);
}

@Pipe({ name: 'activityType', pure: false })
export class ActivityTypePipe implements PipeTransform {
  private readonly translate = inject(TranslateService);

  transform(activityType: string): string {
    const key = `trainings.types.${activityType}`;
    const text = this.translate.instant(key);
    return text === key ? humanize(activityType) : String(text);
  }
}

@Pipe({ name: 'duration' })
export class DurationPipe implements PipeTransform {
  transform(seconds: number): string {
    return formatDuration(seconds);
  }
}

@Pipe({ name: 'kilometers', pure: false })
export class KilometersPipe implements PipeTransform {
  private readonly language = inject(TranslateService).currentLang;

  transform(meters: number | null): string {
    if (!meters) {
      return '–';
    }
    return new Intl.NumberFormat(this.language() ?? undefined, {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(meters / 1000);
  }
}

@Pipe({ name: 'speed', pure: false })
export class SpeedPipe implements PipeTransform {
  private readonly language = inject(TranslateService).currentLang;

  transform(metersPerSecond: number | null, activityType: string): string {
    if (!metersPerSecond) {
      return '–';
    }
    if (usesPace(activityType)) {
      return `${formatDuration(1000 / metersPerSecond)} /km`;
    }
    const kmh = new Intl.NumberFormat(this.language() ?? undefined, {
      maximumFractionDigits: 1,
    }).format(metersPerSecond * 3.6);
    return `${kmh} km/h`;
  }
}

@Pipe({ name: 'hoursMinutes', pure: false })
export class HoursMinutesPipe implements PipeTransform {
  private readonly translate = inject(TranslateService);

  transform(seconds: number): string {
    const minutes = Math.round(seconds / 60);
    return this.translate.instant('trainings.hoursMinutes', {
      hours: Math.floor(minutes / 60),
      minutes: minutes % 60,
    });
  }
}
