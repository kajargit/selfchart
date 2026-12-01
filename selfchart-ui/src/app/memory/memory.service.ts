import { HttpClient, httpResource } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { API_URL } from '../api.config';

export interface MemoryFile {
  name: string;
  size: number;
  updated_at: string;
}

export interface MemoryFileContent extends MemoryFile {
  content: string;
}

export const MEMORY_FILE_MAX_LENGTH = 20000;

const MEMORIES_URL = `${API_URL}/memories`;

@Injectable({ providedIn: 'root' })
export class MemoryService {
  private readonly http = inject(HttpClient);

  readonly list = httpResource<MemoryFile[]>(() => MEMORIES_URL);

  file(name: () => string) {
    return httpResource<MemoryFileContent>(() => this.fileUrl(name()));
  }

  async save(name: string, content: string): Promise<void> {
    await firstValueFrom(this.http.put(this.fileUrl(name), { content }));
    this.list.reload();
  }

  async delete(name: string): Promise<void> {
    await firstValueFrom(this.http.delete(this.fileUrl(name)));
    this.list.reload();
  }

  private fileUrl(name: string): string {
    return `${MEMORIES_URL}/${encodeURIComponent(name)}`;
  }
}
