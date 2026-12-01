import { HttpErrorResponse } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { TranslateService } from '@ngx-translate/core';

export interface ErrorDetail {
  code: string;
  params: Record<string, unknown>;
}

export const UNKNOWN_ERROR = 'unknown';

function isErrorDetail(value: unknown): value is ErrorDetail {
  return (
    typeof value === 'object' &&
    value !== null &&
    typeof (value as ErrorDetail).code === 'string' &&
    typeof (value as ErrorDetail).params === 'object'
  );
}

export function errorDetail(error: unknown): ErrorDetail {
  const detail = error instanceof HttpErrorResponse ? error.error?.detail : error;
  return isErrorDetail(detail) ? detail : { code: UNKNOWN_ERROR, params: {} };
}

@Injectable({ providedIn: 'root' })
export class ErrorMessages {
  private readonly translate = inject(TranslateService);

  message(error: unknown): string {
    const { code, params } = errorDetail(error);
    const key = `errors.${code}`;
    const text = this.translate.instant(key, params);
    return text === key ? String(this.translate.instant(`errors.${UNKNOWN_ERROR}`)) : String(text);
  }
}
