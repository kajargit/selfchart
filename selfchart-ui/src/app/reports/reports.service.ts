import { HttpClient, httpResource } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { API_URL } from '../api.config';

export interface ReportSummary {
  id: number;
  title: string;
  created_at: string;
}

export interface Report extends ReportSummary {
  content: string;
}

export const REPORT_TITLE_MAX_LENGTH = 200;

const REPORTS_URL = `${API_URL}/reports`;

@Injectable({ providedIn: 'root' })
export class ReportsService {
  private readonly http = inject(HttpClient);

  readonly list = httpResource<ReportSummary[]>(() => REPORTS_URL);

  report(id: () => number) {
    return httpResource<Report>(() => this.reportUrl(id()));
  }

  async save(title: string, content: string): Promise<number> {
    const created = await firstValueFrom(
      this.http.post<ReportSummary>(REPORTS_URL, { title, content }),
    );
    this.list.reload();
    return created.id;
  }

  async delete(id: number): Promise<void> {
    await firstValueFrom(this.http.delete(this.reportUrl(id)));
    this.list.reload();
  }

  private reportUrl(id: number): string {
    return `${REPORTS_URL}/${id}`;
  }
}
