import { afterRenderEffect, Component, ElementRef, inject, signal, viewChild } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { TranslatePipe } from '@ngx-translate/core';
import { AnalysesService } from '../analyses/analyses.service';
import { DatePeriodPipe } from '../local-time';
import { MarkdownPipe } from '../markdown.pipe';
import { SaveReport } from '../reports/save-report';
import { ChatService } from './chat.service';
import { CONVERSATIONS_PATH } from './latest-conversation.guard';

@Component({
  selector: 'app-chat',
  imports: [DatePeriodPipe, MarkdownPipe, RouterLink, SaveReport, TranslatePipe],
  templateUrl: './chat.html',
  host: { class: 'flex h-full flex-col' },
})
export class Chat {
  private readonly chat = inject(ChatService);
  private readonly analyses = inject(AnalysesService);
  private readonly router = inject(Router);
  private readonly scrollArea = viewChild.required<ElementRef<HTMLElement>>('scrollArea');

  protected readonly title = this.chat.title;
  protected readonly messages = this.chat.messages;
  protected readonly answering = this.chat.answering;
  protected readonly error = this.chat.error;
  protected readonly question = signal('');

  constructor() {
    afterRenderEffect(() => {
      this.messages();
      this.error();
      const area = this.scrollArea().nativeElement;
      area.scrollTop = area.scrollHeight;
    });
  }

  protected analysisId(filename: string): number | null {
    return this.analyses.findByFilename(filename)?.id ?? null;
  }

  protected async send(): Promise<void> {
    const question = this.question().trim();
    if (!question || this.answering()) {
      return;
    }
    if (this.chat.activeId() === null) {
      const id = await this.chat.createNew();
      if (id === null) {
        return;
      }
      void this.router.navigate([CONVERSATIONS_PATH, id], { replaceUrl: true });
    }

    this.question.set('');
    const answered = await this.chat.ask(question);
    if (!answered && !this.question()) {
      this.question.set(question);
    }
  }

  protected enter(event: KeyboardEvent): void {
    if (!event.shiftKey) {
      event.preventDefault();
      void this.send();
    }
  }

  protected stop(): void {
    this.chat.stop();
  }
}
