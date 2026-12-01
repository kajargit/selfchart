import { Component, inject, input } from '@angular/core';
import { Router } from '@angular/router';
import { TranslatePipe, TranslateService } from '@ngx-translate/core';
import { ConfirmService } from '../confirm/confirm.service';
import { LocalTimePipe } from '../local-time';
import { MarkdownPipe } from '../markdown.pipe';
import { Report, ReportsService } from './reports.service';

@Component({
  selector: 'app-report-view',
  imports: [LocalTimePipe, MarkdownPipe, TranslatePipe],
  templateUrl: './report-view.html',
  host: { class: 'flex h-full flex-col print:block' },
})
export class ReportView {
  readonly id = input.required<number>();

  private readonly confirm = inject(ConfirmService);
  private readonly reports = inject(ReportsService);
  private readonly router = inject(Router);
  private readonly translate = inject(TranslateService);

  protected readonly report = this.reports.report(this.id);

  protected print(): void {
    window.print();
  }

  protected async remove(report: Report): Promise<void> {
    const question = this.translate.instant('reports.deleteConfirm', { title: report.title });
    if (!(await this.confirm.confirmDelete(question))) {
      return;
    }
    await this.reports.delete(report.id);
    void this.router.navigate(['/reports']);
  }
}
