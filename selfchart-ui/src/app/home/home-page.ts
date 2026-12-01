import { Component, computed, inject } from '@angular/core';
import { RouterLink } from '@angular/router';
import { TranslatePipe, TranslateService } from '@ngx-translate/core';
import { AnalysesService } from '../analyses/analyses.service';
import { AuthService } from '../auth/auth.service';
import { BloodPressureChart } from '../blood-pressure/blood-pressure-chart';
import { BloodPressureService } from '../blood-pressure/blood-pressure.service';
import { ConversationsService } from '../conversations/conversations.service';
import { CONVERSATIONS_PATH, NEW_CONVERSATION } from '../conversations/latest-conversation.guard';
import { Icon } from '../icon';
import { LocalDatePipe, LocalTimePipe, wallTime, WallTimePipe } from '../local-time';
import { HoursMinutesPipe, KilometersPipe, mondayOf } from '../trainings/training-format';
import { Training, TrainingsService } from '../trainings/trainings.service';

const DAY_MS = 24 * 60 * 60 * 1000;
const AVERAGE_DAYS = 30;
const RECENT_COUNT = 5;

interface WeekTotal {
  count: number;
  seconds: number;
  meters: number;
}

function weekTotal(trainings: Training[], start: Date): WeekTotal {
  const end = new Date(start);
  end.setDate(end.getDate() + 7);
  const inWeek = trainings.filter((training) => {
    const time = wallTime(training.started_at);
    return time >= start && time < end;
  });
  return {
    count: inWeek.length,
    seconds: inWeek.reduce((sum, training) => sum + training.duration_seconds, 0),
    meters: inWeek.reduce((sum, training) => sum + (training.distance_m ?? 0), 0),
  };
}

@Component({
  selector: 'app-home-page',
  imports: [
    BloodPressureChart,
    HoursMinutesPipe,
    Icon,
    KilometersPipe,
    LocalDatePipe,
    LocalTimePipe,
    RouterLink,
    TranslatePipe,
    WallTimePipe,
  ],
  templateUrl: './home-page.html',
})
export class HomePage {
  private readonly translate = inject(TranslateService);
  private readonly language = this.translate.currentLang;

  protected readonly user = inject(AuthService).user;
  protected readonly readings = inject(BloodPressureService).list;
  protected readonly analyses = inject(AnalysesService).list;
  protected readonly conversations = inject(ConversationsService).list;
  protected readonly trainings = inject(TrainingsService).list;
  protected readonly conversationsPath = CONVERSATIONS_PATH;
  protected readonly newConversation = NEW_CONVERSATION;
  protected readonly averageDays = AVERAGE_DAYS;

  protected readonly today = computed(() =>
    new Intl.DateTimeFormat(this.language() ?? undefined, { dateStyle: 'full' }).format(new Date()),
  );

  protected readonly latestReading = computed(() => this.readings.value()?.[0] ?? null);

  protected readonly average = computed(() => {
    const from = Date.now() - AVERAGE_DAYS * DAY_MS;
    const recent = (this.readings.value() ?? []).filter(
      (reading) => wallTime(reading.measured_at).getTime() >= from,
    );
    if (!recent.length) {
      return null;
    }
    const mean = (values: number[]) =>
      Math.round(values.reduce((sum, value) => sum + value, 0) / values.length);
    return {
      systolic: mean(recent.map((reading) => reading.systolic)),
      diastolic: mean(recent.map((reading) => reading.diastolic)),
      count: recent.length,
    };
  });

  protected readonly trainingWeeks = computed(() => {
    const trainings = this.trainings.value() ?? [];
    const current = mondayOf(new Date());
    const previous = new Date(current);
    previous.setDate(previous.getDate() - 7);
    return { current: weekTotal(trainings, current), previous: weekTotal(trainings, previous) };
  });

  protected readonly recentAnalyses = computed(() =>
    (this.analyses.value() ?? []).slice(0, RECENT_COUNT),
  );

  protected readonly recentConversations = computed(() =>
    (this.conversations.value() ?? []).slice(0, RECENT_COUNT),
  );
}
