import { inject, Injectable, signal } from '@angular/core';
import { Router } from '@angular/router';
import { TranslateService } from '@ngx-translate/core';
import { LOGIN_PATH } from '../auth/auth.guard';
import { AuthService } from '../auth/auth.service';
import { ErrorMessages } from '../errors';
import { CONVERSATIONS_URL, ConversationsService, MessageView } from './conversations.service';
import { serverSentEvents } from './sse';

@Injectable({ providedIn: 'root' })
export class ChatService {
  private readonly conversations = inject(ConversationsService);
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  private readonly errors = inject(ErrorMessages);
  private readonly translate = inject(TranslateService);

  private readonly activeIdSignal = signal<number | null>(null);
  private readonly titleSignal = signal<string | null>(null);
  private readonly messagesSignal = signal<MessageView[]>([]);
  private readonly answeringSignal = signal(false);
  private readonly errorSignal = signal<string | null>(null);
  private abortController: AbortController | null = null;

  readonly activeId = this.activeIdSignal.asReadonly();
  readonly title = this.titleSignal.asReadonly();
  readonly messages = this.messagesSignal.asReadonly();
  readonly answering = this.answeringSignal.asReadonly();
  readonly error = this.errorSignal.asReadonly();

  async open(id: number | null): Promise<void> {
    if (id !== null && id === this.activeIdSignal()) {
      return;
    }
    this.stop();
    this.activeIdSignal.set(id);
    this.titleSignal.set(null);
    this.messagesSignal.set([]);
    this.errorSignal.set(null);
    if (id === null) {
      return;
    }

    try {
      const conversation = await this.conversations.load(id);
      if (this.activeIdSignal() === id) {
        this.titleSignal.set(conversation.title || null);
        this.messagesSignal.set(conversation.messages);
      }
    } catch (error) {
      if (this.activeIdSignal() === id) {
        this.errorSignal.set(this.errors.message(error));
      }
    }
  }

  async createNew(): Promise<number | null> {
    try {
      const id = await this.conversations.create();
      this.activeIdSignal.set(id);
      return id;
    } catch (error) {
      this.errorSignal.set(this.errors.message(error));
      return null;
    }
  }

  async ask(question: string): Promise<boolean> {
    const id = this.activeIdSignal();
    if (id === null) {
      return false;
    }
    this.messagesSignal.update((messages) => [
      ...messages,
      { role: 'user', text: question, files: [], blood_pressure: [], trainings: [], memories: [] },
      { role: 'assistant', text: '', files: [], blood_pressure: [], trainings: [], memories: [] },
    ]);
    this.errorSignal.set(null);
    this.answeringSignal.set(true);
    this.abortController = new AbortController();

    try {
      await this.streamAnswer(id, question, this.abortController.signal);
    } catch (error) {
      if (!(error instanceof DOMException && error.name === 'AbortError')) {
        this.errorSignal.set(this.translate.instant('chat.connectionFailed'));
      }
    } finally {
      this.answeringSignal.set(false);
      this.abortController = null;
      this.conversations.list.reload();
    }

    return this.dropUnansweredQuestion();
  }

  stop(): void {
    this.abortController?.abort();
  }

  private async streamAnswer(id: number, question: string, signal: AbortSignal): Promise<void> {
    const response = await fetch(`${CONVERSATIONS_URL}/${id}/messages`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: question }),
      signal,
    });
    if (response.status === 401) {
      this.auth.clear();
      void this.router.navigate([LOGIN_PATH]);
      return;
    }
    if (!response.ok || !response.body) {
      const body = await response.json().catch(() => null);
      this.errorSignal.set(this.errors.message(body?.detail));
      return;
    }

    for await (const event of serverSentEvents(response.body)) {
      if (event.event === 'text') {
        this.appendText(JSON.parse(event.data));
      } else if (event.event === 'file') {
        this.addName('files', JSON.parse(event.data));
      } else if (event.event === 'blood_pressure') {
        this.addName('blood_pressure', JSON.parse(event.data));
      } else if (event.event === 'trainings') {
        this.addName('trainings', JSON.parse(event.data));
      } else if (event.event === 'memory') {
        this.addName('memories', JSON.parse(event.data));
      } else if (event.event === 'title') {
        this.titleSignal.set(JSON.parse(event.data));
      } else if (event.event === 'error') {
        this.errorSignal.set(this.errors.message(JSON.parse(event.data)));
      }
    }
  }

  private appendText(text: string): void {
    this.messagesSignal.update((messages) => {
      const last = messages[messages.length - 1];
      return [...messages.slice(0, -1), { ...last, text: last.text + text }];
    });
  }

  private addName(
    field: 'files' | 'blood_pressure' | 'trainings' | 'memories',
    name: string,
  ): void {
    this.messagesSignal.update((messages) => {
      const last = messages[messages.length - 1];
      if (last[field].includes(name)) {
        return messages;
      }
      return [...messages.slice(0, -1), { ...last, [field]: [...last[field], name] }];
    });
  }

  private dropUnansweredQuestion(): boolean {
    const messages = this.messagesSignal();
    const answered = messages[messages.length - 1]?.text !== '';
    if (!answered) {
      this.messagesSignal.set(messages.slice(0, -2));
    }
    return answered;
  }
}
