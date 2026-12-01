import { HttpErrorResponse } from '@angular/common/http';
import { Component, inject, OnInit, signal } from '@angular/core';
import { Router } from '@angular/router';
import { TranslatePipe, TranslateService } from '@ngx-translate/core';
import { ErrorMessages } from '../errors';
import { DEFAULT_LANGUAGE, isLanguage, Language } from '../i18n';
import { LanguageSwitch } from '../language-switch';
import { Logo } from '../logo';
import { SETTINGS_PATH } from '../settings/settings-path';
import { AuthService } from './auth.service';
import { passwordProblem } from './password';

type PageState = 'loading' | 'unreachable' | 'setup' | 'login';

interface LabRow {
  name: string;
  value: string;
  rangeFrom: number;
  rangeTo: number;
  position: number;
}

@Component({
  selector: 'app-login-page',
  imports: [LanguageSwitch, Logo, TranslatePipe],
  templateUrl: './login-page.html',
  styleUrl: './login-page.css',
  host: {
    class: 'grid min-h-dvh bg-white min-[861px]:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]',
  },
})
export class LoginPage implements OnInit {
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  private readonly errors = inject(ErrorMessages);
  private readonly translate = inject(TranslateService);

  protected readonly labRows: LabRow[] = [
    { name: 'hemoglobin', value: '142 g/L', rangeFrom: 25, rangeTo: 75, position: 55 },
    { name: 'ldl', value: '2,9 mmol/L', rangeFrom: 0, rangeTo: 60, position: 48 },
    { name: 'ferritin', value: '84 µg/L', rangeFrom: 15, rangeTo: 80, position: 40 },
  ];
  protected readonly trainingBars = [45, 0, 70, 35, 90, 0, 60];

  protected readonly state = signal<PageState>('loading');
  protected readonly username = signal('');
  protected readonly password = signal('');
  protected readonly passwordAgain = signal('');
  protected readonly showPassword = signal(false);
  protected readonly accepted = signal(false);
  protected readonly busy = signal(false);
  protected readonly error = signal<string | null>(null);

  ngOnInit(): void {
    void this.start();
  }

  protected async start(): Promise<void> {
    this.state.set('loading');
    this.error.set(null);
    try {
      if (await this.auth.loadCurrentUser()) {
        await this.router.navigate(['/']);
        return;
      }
      this.state.set((await this.auth.needsSetup()) ? 'setup' : 'login');
    } catch {
      this.state.set('unreachable');
    }
  }

  protected changeLanguage(language: Language): void {
    void this.auth.setLanguage(language);
  }

  protected async submit(): Promise<void> {
    if (this.busy()) {
      return;
    }
    if (this.state() === 'setup') {
      const problem = this.setupProblem();
      if (problem) {
        this.error.set(problem);
        return;
      }
    }
    this.busy.set(true);
    this.error.set(null);
    try {
      const username = this.username().trim();
      if (this.state() === 'setup') {
        await this.auth.setup(username, this.password(), this.currentLanguage());
        await this.router.navigate([SETTINGS_PATH]);
      } else {
        await this.auth.login(username, this.password());
        await this.router.navigate(['/']);
      }
    } catch (error) {
      if (error instanceof HttpErrorResponse && error.status === 409 && this.state() === 'setup') {
        this.state.set('login');
      }
      this.error.set(this.errors.message(error));
    } finally {
      this.busy.set(false);
    }
  }

  private setupProblem(): string | null {
    const problem = passwordProblem(this.password());
    if (problem) {
      return this.translate.instant(`errors.${problem}`);
    }
    if (this.password() !== this.passwordAgain()) {
      return this.translate.instant('auth.passwordsDiffer');
    }
    return null;
  }

  private currentLanguage(): Language {
    const language = this.translate.getCurrentLang();
    return language && isLanguage(language) ? language : DEFAULT_LANGUAGE;
  }
}
