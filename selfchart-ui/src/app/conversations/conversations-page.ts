import { Component, effect, inject, input, untracked } from '@angular/core';
import { Router, RouterLink, RouterLinkActive } from '@angular/router';
import { TranslatePipe, TranslateService } from '@ngx-translate/core';
import { ConfirmService } from '../confirm/confirm.service';
import { AnalysesService } from '../analyses/analyses.service';
import { LocalTimePipe } from '../local-time';
import { Chat } from './chat';
import { ChatService } from './chat.service';
import { ConversationsService, ConversationSummary } from './conversations.service';
import { CONVERSATIONS_PATH, NEW_CONVERSATION } from './latest-conversation.guard';

@Component({
  selector: 'app-conversations-page',
  imports: [Chat, LocalTimePipe, RouterLink, RouterLinkActive, TranslatePipe],
  templateUrl: './conversations-page.html',
  host: { class: 'flex h-full' },
})
export class ConversationsPage {
  readonly id = input.required<string>();

  private readonly confirm = inject(ConfirmService);
  private readonly conversations = inject(ConversationsService);
  private readonly chat = inject(ChatService);
  private readonly router = inject(Router);
  private readonly translate = inject(TranslateService);

  protected readonly list = this.conversations.list;
  protected readonly answering = this.chat.answering;
  protected readonly newConversation = NEW_CONVERSATION;

  constructor() {
    inject(AnalysesService).list.reload();
    effect(() => {
      const id = Number(this.id());
      untracked(() => this.chat.open(Number.isInteger(id) ? id : null));
    });
  }

  protected title(conversation: ConversationSummary): string {
    return conversation.title || this.translate.instant('chat.newConversation');
  }

  protected async remove(conversation: ConversationSummary): Promise<void> {
    const question = this.translate.instant('chat.deleteConfirm', {
      title: this.title(conversation),
    });
    if (!(await this.confirm.confirmDelete(question))) {
      return;
    }
    await this.conversations.delete(conversation.id);
    if (this.chat.activeId() === conversation.id) {
      void this.router.navigate([CONVERSATIONS_PATH]);
    }
  }
}
