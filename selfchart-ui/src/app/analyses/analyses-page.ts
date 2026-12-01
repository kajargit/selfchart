import { Component, computed, inject, input } from '@angular/core';
import { Router, RouterLink, RouterLinkActive } from '@angular/router';
import { TranslatePipe } from '@ngx-translate/core';
import { LocalDatePipe } from '../local-time';
import { Analysis, AnalysesService } from './analyses.service';
import { AnalysisPreview } from './analysis-preview';
import { UploadForm } from './upload-form';

export const ANALYSES_PATH = '/analyses';
export const NEW_ANALYSIS = 'new';

@Component({
  selector: 'app-analyses-page',
  imports: [
    AnalysisPreview,
    LocalDatePipe,
    RouterLink,
    RouterLinkActive,
    TranslatePipe,
    UploadForm,
  ],
  templateUrl: './analyses-page.html',
  host: { class: 'flex h-full' },
})
export class AnalysesPage {
  readonly file = input<string>();

  private readonly analyses = inject(AnalysesService);
  private readonly router = inject(Router);

  protected readonly list = this.analyses.list;
  protected readonly newAnalysis = NEW_ANALYSIS;
  protected readonly uploading = computed(() => this.file() === NEW_ANALYSIS);
  protected readonly selected = computed(() => {
    const id = Number(this.file());
    return this.list.value()?.find((analysis) => analysis.id === id) ?? null;
  });

  constructor() {
    this.list.reload();
  }

  protected show(analysis: Analysis | null): void {
    void this.router.navigate([ANALYSES_PATH], {
      queryParams: { file: analysis?.id ?? null },
    });
  }
}
