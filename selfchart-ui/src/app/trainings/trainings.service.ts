import { HttpClient, httpResource } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { API_URL } from '../api.config';

export interface Training {
  id: number;
  started_at: string;
  activity_type: string;
  name: string | null;
  duration_seconds: number;
  moving_duration_seconds: number | null;
  distance_m: number | null;
  average_hr: number | null;
  max_hr: number | null;
  average_speed: number | null;
  elevation_gain: number | null;
  calories: number | null;
  hr_zone_seconds: (number | null)[];
}

export interface SyncResult {
  imported: number;
  existing: number;
}

export const TRAININGS_URL = `${API_URL}/trainings`;

@Injectable({ providedIn: 'root' })
export class TrainingsService {
  private readonly http = inject(HttpClient);

  readonly list = httpResource<Training[]>(() => TRAININGS_URL);

  async sync(): Promise<SyncResult> {
    const result = await firstValueFrom(this.http.post<SyncResult>(`${TRAININGS_URL}/sync`, null));
    this.list.reload();
    return result;
  }
}
