import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { inject, Injectable, signal } from '@angular/core';
import { TranslateService } from '@ngx-translate/core';
import { firstValueFrom } from 'rxjs';
import { API_URL } from '../api.config';
import { Language } from '../i18n';

export interface CurrentUser {
  id: number;
  username: string;
  language: Language;
}

interface SetupStatus {
  needs_setup: boolean;
}

export const AUTH_URL = `${API_URL}/auth`;

@Injectable({ providedIn: 'root' })
export class AuthService {
  private readonly http = inject(HttpClient);
  private readonly translate = inject(TranslateService);

  private readonly currentUser = signal<CurrentUser | null>(null);
  readonly user = this.currentUser.asReadonly();

  async loadCurrentUser(): Promise<CurrentUser | null> {
    try {
      return this.signedIn(await firstValueFrom(this.http.get<CurrentUser>(`${AUTH_URL}/me`)));
    } catch (error) {
      if (error instanceof HttpErrorResponse && error.status === 401) {
        this.clear();
        return null;
      }
      throw error;
    }
  }

  async needsSetup(): Promise<boolean> {
    const status = await firstValueFrom(this.http.get<SetupStatus>(`${AUTH_URL}/setup`));
    return status.needs_setup;
  }

  async login(username: string, password: string): Promise<CurrentUser> {
    return this.signedIn(
      await firstValueFrom(
        this.http.post<CurrentUser>(`${AUTH_URL}/login`, { username, password }),
      ),
    );
  }

  async setup(username: string, password: string, language: Language): Promise<CurrentUser> {
    return this.signedIn(
      await firstValueFrom(
        this.http.post<CurrentUser>(`${AUTH_URL}/setup`, { username, password, language }),
      ),
    );
  }

  async logout(): Promise<void> {
    await firstValueFrom(this.http.post(`${AUTH_URL}/logout`, null));
    this.clear();
  }

  async setLanguage(language: Language): Promise<void> {
    this.translate.use(language);
    if (this.currentUser()) {
      this.signedIn(
        await firstValueFrom(this.http.put<CurrentUser>(`${AUTH_URL}/me/language`, { language })),
      );
    }
  }

  clear(): void {
    this.currentUser.set(null);
  }

  private signedIn(user: CurrentUser): CurrentUser {
    this.currentUser.set(user);
    this.translate.use(user.language);
    return user;
  }
}
