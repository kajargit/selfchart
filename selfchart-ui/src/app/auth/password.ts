export const MIN_PASSWORD_LENGTH = 8;

const SPECIAL_CHARACTER = /[^\p{L}\p{N}\s]/u;

export type PasswordProblem = 'password_too_short' | 'password_needs_special';

export function passwordProblem(password: string): PasswordProblem | null {
  if (password.length < MIN_PASSWORD_LENGTH) {
    return 'password_too_short';
  }
  if (!SPECIAL_CHARACTER.test(password)) {
    return 'password_needs_special';
  }
  return null;
}
