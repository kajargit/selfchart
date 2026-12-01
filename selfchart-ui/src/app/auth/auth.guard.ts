import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { AuthService } from './auth.service';

export const LOGIN_PATH = '/login';

export const authGuard: CanActivateFn = async () => {
  const auth = inject(AuthService);
  const router = inject(Router);
  if (auth.user()) {
    return true;
  }
  try {
    return (await auth.loadCurrentUser()) ? true : router.createUrlTree([LOGIN_PATH]);
  } catch {
    return router.createUrlTree([LOGIN_PATH]);
  }
};
