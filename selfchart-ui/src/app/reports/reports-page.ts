import { Component, computed, inject, input } from '@angular/core';
import { RouterLink, RouterLinkActive } from '@angular/router';
import { TranslatePipe } from '@ngx-translate/core';
import { LocalTimePipe } from '../local-time';
import { ReportView } from './report-view';
import { ReportsService } from './reports.service';

@Component({
  selector: 'app-reports-page',
  imports: [LocalTimePipe, ReportView, RouterLink, RouterLinkActive, TranslatePipe],
  templateUrl: './reports-page.html',
  host: { class: 'flex h-full print:block' },
})
export class ReportsPage {
  readonly report = input<string>();

  protected readonly list = inject(ReportsService).list;
  protected readonly reportId = computed(() => {
    const id = Number(this.report());
    return Number.isInteger(id) && id > 0 ? id : null;
  });

  constructor() {
    this.list.reload();
  }
}
