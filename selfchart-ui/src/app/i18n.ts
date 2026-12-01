import { TranslateLoader } from '@ngx-translate/core';
import { Observable, of } from 'rxjs';
import { en } from '../i18n/en';
import { et, Translations } from '../i18n/et';

export type Language = 'et' | 'en';

export const LANGUAGES: readonly Language[] = ['et', 'en'];
export const DEFAULT_LANGUAGE: Language = 'et';

const TRANSLATIONS: Record<Language, Translations> = { et, en };

export function isLanguage(value: string): value is Language {
  return (LANGUAGES as readonly string[]).includes(value);
}

export function browserLanguage(): Language {
  const language = navigator.language.slice(0, 2);
  return isLanguage(language) ? language : DEFAULT_LANGUAGE;
}

export class StaticTranslateLoader implements TranslateLoader {
  getTranslation(language: string): Observable<Translations> {
    if (!isLanguage(language)) {
      throw new Error(`Unknown language: ${language}`);
    }
    return of(TRANSLATIONS[language]);
  }
}
