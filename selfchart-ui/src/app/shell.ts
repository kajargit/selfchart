import { Component, inject, signal } from '@angular/core';
import { Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { TranslatePipe } from '@ngx-translate/core';
import { LOGIN_PATH } from './auth/auth.guard';
import { AuthService } from './auth/auth.service';
import { Language } from './i18n';
import { Icon, IconName } from './icon';
import { LanguageSwitch } from './language-switch';
import { Logo } from './logo';

const SETTINGS_ITEM_PATH = '/settings';

interface NavItem {
  path: string;
  icon: IconName;
  label: string;
}

const ITEMS: NavItem[] = [
  { path: '/home', icon: 'home', label: 'nav.home' },
  { path: '/analyses', icon: 'analyses', label: 'nav.analyses' },
  { path: '/blood-pressure', icon: 'bloodPressure', label: 'nav.bloodPressure' },
  { path: '/trainings', icon: 'trainings', label: 'nav.trainings' },
  { path: '/conversations', icon: 'conversation', label: 'nav.conversation' },
  { path: '/reports', icon: 'reports', label: 'nav.reports' },
  { path: '/memory', icon: 'memory', label: 'nav.memory' },
  { path: SETTINGS_ITEM_PATH, icon: 'settings', label: 'nav.settings' },
];

@Component({
  selector: 'app-shell',
  imports: [Icon, LanguageSwitch, Logo, RouterLink, RouterLinkActive, RouterOutlet, TranslatePipe],
  templateUrl: './shell.html',
  host: { class: 'flex h-dvh print:block print:h-auto' },
})
export class Shell {
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);

  protected readonly user = this.auth.user;
  protected readonly items = ITEMS;
  protected readonly settingsPath = SETTINGS_ITEM_PATH;
  protected readonly menuOpen = signal(false);
  protected readonly languageError = signal(false);
  protected readonly loggingOut = signal(false);

  protected async changeLanguage(language: Language): Promise<void> {
    this.languageError.set(false);
    try {
      await this.auth.setLanguage(language);
    } catch {
      this.languageError.set(true);
    }
  }

  protected async logout(): Promise<void> {
    this.loggingOut.set(true);
    try {
      this.menuOpen.set(false);
      await this.auth.logout();
      await this.router.navigate([LOGIN_PATH]);
    } finally {
      this.loggingOut.set(false);
    }
  }
}
