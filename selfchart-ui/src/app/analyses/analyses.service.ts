import { HttpClient, httpResource } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { API_URL } from '../api.config';
import { ErrorDetail } from '../errors';

export interface Analysis {
  id: number;
  filename: string;
  study_date: string;
  kind: string;
  media_type: string;
}

export type AnalysisChanges = Partial<Pick<Analysis, 'filename' | 'study_date' | 'kind'>>;

export const ANALYSES_URL = `${API_URL}/analyses`;
export const MAX_FILE_MB = 20;
export const ALLOWED_EXTENSIONS = ['.pdf', '.txt'];
export const KIND_MAX_LENGTH = 100;
export const FILENAME_MAX_LENGTH = 200;

export function fileProblem(file: File): ErrorDetail | null {
  const name = file.name.toLowerCase();
  if (!ALLOWED_EXTENSIONS.some((extension) => name.endsWith(extension))) {
    return { code: 'analysis_file_type_unsupported', params: {} };
  }
  if (file.size > MAX_FILE_MB * 1024 * 1024) {
    return { code: 'analysis_file_too_large', params: { max_mb: MAX_FILE_MB } };
  }
  return null;
}

@Injectable({ providedIn: 'root' })
export class AnalysesService {
  private readonly http = inject(HttpClient);

  readonly list = httpResource<Analysis[]>(() => ANALYSES_URL);
  readonly kinds = httpResource<string[]>(() => `${ANALYSES_URL}/kinds`);

  fileUrl(id: number): string {
    return `${ANALYSES_URL}/${id}`;
  }

  downloadUrl(id: number): string {
    return `${this.fileUrl(id)}?download=true`;
  }

  findByFilename(filename: string): Analysis | undefined {
    return this.list.value()?.find((analysis) => analysis.filename === filename);
  }

  async upload(file: File, studyDate: string, kind: string): Promise<Analysis> {
    const form = new FormData();
    form.append('file', file);
    form.append('study_date', studyDate);
    form.append('kind', kind);
    const analysis = await firstValueFrom(this.http.post<Analysis>(ANALYSES_URL, form));
    this.reload();
    return analysis;
  }

  async update(id: number, changes: AnalysisChanges): Promise<Analysis> {
    const analysis = await firstValueFrom(this.http.patch<Analysis>(this.fileUrl(id), changes));
    this.reload();
    return analysis;
  }

  async delete(id: number): Promise<void> {
    await firstValueFrom(this.http.delete(this.fileUrl(id)));
    this.reload();
  }

  private reload(): void {
    this.list.reload();
    this.kinds.reload();
  }
}
