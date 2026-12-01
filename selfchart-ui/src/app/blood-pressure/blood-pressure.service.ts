import { HttpClient, httpResource } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { API_URL } from '../api.config';

export interface Reading {
  id: number;
  measured_at: string;
  systolic: number;
  diastolic: number;
  pulse: number;
  note: string | null;
}

export type ReadingInput = Omit<Reading, 'id'>;

export interface Range {
  min: number;
  max: number;
}

export const LIMITS = {
  systolic: { min: 50, max: 300 },
  diastolic: { min: 30, max: 200 },
  pulse: { min: 20, max: 250 },
} satisfies Record<string, Range>;

export const NOTE_MAX_LENGTH = 500;
export const BLOOD_PRESSURE_URL = `${API_URL}/blood-pressure`;

@Injectable({ providedIn: 'root' })
export class BloodPressureService {
  private readonly http = inject(HttpClient);

  readonly list = httpResource<Reading[]>(() => BLOOD_PRESSURE_URL);

  async create(reading: ReadingInput): Promise<Reading> {
    const created = await firstValueFrom(this.http.post<Reading>(BLOOD_PRESSURE_URL, reading));
    this.list.reload();
    return created;
  }

  async update(id: number, reading: ReadingInput): Promise<Reading> {
    const updated = await firstValueFrom(
      this.http.patch<Reading>(`${BLOOD_PRESSURE_URL}/${id}`, reading),
    );
    this.list.reload();
    return updated;
  }

  async delete(id: number): Promise<void> {
    await firstValueFrom(this.http.delete(`${BLOOD_PRESSURE_URL}/${id}`));
    this.list.reload();
  }
}
