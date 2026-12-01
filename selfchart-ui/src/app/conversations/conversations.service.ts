import { HttpClient, httpResource } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { API_URL } from '../api.config';

export interface ConversationSummary {
  id: number;
  title: string;
  updated_at: string;
}

export interface MessageView {
  role: 'user' | 'assistant';
  text: string;
  files: string[];
  blood_pressure: string[];
  trainings: string[];
  memories: string[];
}

export interface ConversationDetail {
  id: number;
  title: string;
  messages: MessageView[];
}

export const CONVERSATIONS_URL = `${API_URL}/conversations`;

@Injectable({ providedIn: 'root' })
export class ConversationsService {
  private readonly http = inject(HttpClient);

  readonly list = httpResource<ConversationSummary[]>(() => CONVERSATIONS_URL);

  async latestId(): Promise<number | null> {
    const conversations = await firstValueFrom(
      this.http.get<ConversationSummary[]>(CONVERSATIONS_URL),
    );
    return conversations[0]?.id ?? null;
  }

  load(id: number): Promise<ConversationDetail> {
    return firstValueFrom(this.http.get<ConversationDetail>(`${CONVERSATIONS_URL}/${id}`));
  }

  async create(): Promise<number> {
    const created = await firstValueFrom(this.http.post<{ id: number }>(CONVERSATIONS_URL, null));
    this.list.reload();
    return created.id;
  }

  async delete(id: number): Promise<void> {
    await firstValueFrom(this.http.delete(`${CONVERSATIONS_URL}/${id}`));
    this.list.reload();
  }
}
