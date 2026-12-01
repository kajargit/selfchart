import { Component, computed, inject, input, linkedSignal, output, signal } from '@angular/core';
import { TranslatePipe } from '@ngx-translate/core';
import { DateInput } from '../date-input/date-input';
import { ErrorMessages } from '../errors';
import { dateTimeInput, withLocalOffset } from '../local-time';
import {
  BloodPressureService,
  LIMITS,
  NOTE_MAX_LENGTH,
  Range,
  Reading,
  ReadingInput,
} from './blood-pressure.service';

const DATE_LENGTH = 10;
const DATE_TIME_INPUT_LENGTH = 16;
const TIME = /^([01]?\d|2[0-3])[:.]([0-5]\d)$/;

function whole(value: string, range: Range): number | null {
  const number = Number(value);
  return value.trim() && Number.isInteger(number) && number >= range.min && number <= range.max
    ? number
    : null;
}

@Component({
  selector: 'app-reading-form',
  imports: [DateInput, TranslatePipe],
  templateUrl: './reading-form.html',
  host: { class: 'block' },
})
export class ReadingForm {
  readonly reading = input<Reading | null>(null);
  readonly saved = output<Reading>();
  readonly cancelled = output<void>();

  private readonly bloodPressure = inject(BloodPressureService);
  private readonly errors = inject(ErrorMessages);

  protected readonly limits = LIMITS;
  protected readonly noteMaxLength = NOTE_MAX_LENGTH;
  protected readonly now = signal(dateTimeInput(new Date()));

  private readonly initialMeasuredAt = computed(
    () => this.reading()?.measured_at.slice(0, DATE_TIME_INPUT_LENGTH) ?? this.now(),
  );
  protected readonly today = computed(() => this.now().slice(0, DATE_LENGTH));
  protected readonly measuredDate = linkedSignal(() =>
    this.initialMeasuredAt().slice(0, DATE_LENGTH),
  );
  protected readonly measuredTime = linkedSignal(() =>
    this.initialMeasuredAt().slice(DATE_LENGTH + 1),
  );
  protected readonly timeInvalid = computed(
    () => !!this.measuredTime().trim() && !TIME.test(this.measuredTime().trim()),
  );
  protected readonly measuredAt = computed(() => {
    const match = TIME.exec(this.measuredTime().trim());
    if (!this.measuredDate() || !match) {
      return '';
    }
    return `${this.measuredDate()}T${match[1].padStart(2, '0')}:${match[2]}`;
  });
  protected readonly systolic = linkedSignal(() => String(this.reading()?.systolic ?? ''));
  protected readonly diastolic = linkedSignal(() => String(this.reading()?.diastolic ?? ''));
  protected readonly pulse = linkedSignal(() => String(this.reading()?.pulse ?? ''));
  protected readonly note = linkedSignal(() => this.reading()?.note ?? '');
  protected readonly busy = signal(false);
  protected readonly error = signal<string | null>(null);

  private readonly values = computed<ReadingInput | null>(() => {
    const systolic = whole(this.systolic(), LIMITS.systolic);
    const diastolic = whole(this.diastolic(), LIMITS.diastolic);
    const pulse = whole(this.pulse(), LIMITS.pulse);
    if (!this.measuredAt() || systolic === null || diastolic === null || pulse === null) {
      return null;
    }
    return {
      measured_at: withLocalOffset(this.measuredAt()),
      systolic,
      diastolic,
      pulse,
      note: this.note().trim() || null,
    };
  });

  protected readonly pressuresSwapped = computed(() => {
    const values = this.values();
    return !!values && values.systolic <= values.diastolic;
  });

  protected readonly ready = computed(() => !!this.values() && !this.pressuresSwapped());

  protected async submit(): Promise<void> {
    const values = this.values();
    if (!values || !this.ready() || this.busy()) {
      return;
    }
    const editing = this.reading();
    this.busy.set(true);
    this.error.set(null);
    try {
      const saved = editing
        ? await this.bloodPressure.update(editing.id, values)
        : await this.bloodPressure.create(values);
      if (!editing) {
        this.clear();
      }
      this.saved.emit(saved);
    } catch (error) {
      this.error.set(this.errors.message(error));
    } finally {
      this.busy.set(false);
    }
  }

  private clear(): void {
    this.now.set(dateTimeInput(new Date()));
    this.measuredDate.set(this.initialMeasuredAt().slice(0, DATE_LENGTH));
    this.measuredTime.set(this.initialMeasuredAt().slice(DATE_LENGTH + 1));
    this.systolic.set('');
    this.diastolic.set('');
    this.pulse.set('');
    this.note.set('');
  }
}
