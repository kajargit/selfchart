import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { ConversationsService } from './conversations.service';

export const CONVERSATIONS_PATH = '/conversations';
export const NEW_CONVERSATION = 'new';

export const latestConversation: CanActivateFn = async () => {
  const router = inject(Router);
  const conversations = inject(ConversationsService);
  try {
    const id = await conversations.latestId();
    return router.createUrlTree([CONVERSATIONS_PATH, id ?? NEW_CONVERSATION]);
  } catch {
    return router.createUrlTree([CONVERSATIONS_PATH, NEW_CONVERSATION]);
  }
};
