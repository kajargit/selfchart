import { Component, input } from '@angular/core';

@Component({
  selector: 'app-logo',
  template: `
    <svg [attr.width]="size()" [attr.height]="size()" viewBox="0 0 32 32" aria-hidden="true">
      <rect
        width="32"
        height="32"
        rx="7"
        [attr.class]="inverted() ? 'fill-white' : 'fill-brand-700'"
      />
      <g [attr.class]="inverted() ? 'fill-brand-700 stroke-brand-700' : 'fill-white stroke-white'">
        <circle cx="16" cy="7.6" r="3" stroke="none" />
        <path
          d="M16 12.6v6.6M16 13.6l-5.6-4.2M16 13.6l5.6-4.2M16 19.2l-4.6 6.4M16 19.2l4.6 6.4"
          fill="none"
          stroke-width="3"
          stroke-linecap="round"
          stroke-linejoin="round"
        />
      </g>
    </svg>
  `,
  host: { class: 'block shrink-0' },
})
export class Logo {
  readonly size = input(24);
  readonly inverted = input(false);
}
