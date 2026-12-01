import { Component, inject, input } from '@angular/core';
import { RouterLink, RouterLinkActive } from '@angular/router';
import { TranslatePipe } from '@ngx-translate/core';
import { LocalTimePipe } from '../local-time';
import { MemoryFileView } from './memory-file';
import { MemoryService } from './memory.service';

@Component({
  selector: 'app-memory-page',
  imports: [LocalTimePipe, MemoryFileView, RouterLink, RouterLinkActive, TranslatePipe],
  templateUrl: './memory-page.html',
  host: { class: 'flex h-full' },
})
export class MemoryPage {
  readonly file = input<string>();

  protected readonly list = inject(MemoryService).list;

  constructor() {
    this.list.reload();
  }
}
