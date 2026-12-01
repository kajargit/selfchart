import { Component, inject, signal } from '@angular/core';
import { TranslatePipe, TranslateService } from '@ngx-translate/core';
import { ConfirmService } from '../confirm/confirm.service';
import { ErrorMessages } from '../errors';
import { WallTimePipe } from '../local-time';
import { BloodPressureChart } from './blood-pressure-chart';
import { BloodPressureService, Reading } from './blood-pressure.service';
import { ReadingForm } from './reading-form';

@Component({
  selector: 'app-blood-pressure-page',
  imports: [BloodPressureChart, ReadingForm, TranslatePipe, WallTimePipe],
  templateUrl: './blood-pressure-page.html',
  host: { class: 'block h-full overflow-y-auto' },
})
export class BloodPressurePage {
  private readonly confirm = inject(ConfirmService);
  private readonly bloodPressure = inject(BloodPressureService);
  private readonly translate = inject(TranslateService);
  private readonly errors = inject(ErrorMessages);
  private readonly wallTime = new WallTimePipe();

  protected readonly list = this.bloodPressure.list;
  protected readonly editing = signal<Reading | null>(null);
  protected readonly deleting = signal<number | null>(null);
  protected readonly error = signal<string | null>(null);

  constructor() {
    this.list.reload();
  }

  protected edit(reading: Reading): void {
    this.error.set(null);
    this.editing.set(reading);
  }

  protected async delete(reading: Reading): Promise<void> {
    const question = this.translate.instant('bloodPressure.deleteConfirm', {
      time: this.wallTime.transform(reading.measured_at),
      pressure: `${reading.systolic}/${reading.diastolic}`,
    });
    if (this.deleting() !== null || !(await this.confirm.confirmDelete(question))) {
      return;
    }
    this.deleting.set(reading.id);
    this.error.set(null);
    try {
      await this.bloodPressure.delete(reading.id);
      if (this.editing()?.id === reading.id) {
        this.editing.set(null);
      }
    } catch (error) {
      this.error.set(this.errors.message(error));
    } finally {
      this.deleting.set(null);
    }
  }
}
