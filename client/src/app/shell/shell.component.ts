import { ChangeDetectionStrategy, Component } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { HealthIndicatorComponent } from './health-indicator.component';
import { NAV_GROUPS } from './nav';

@Component({
  selector: 'jae-shell',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterOutlet, RouterLink, RouterLinkActive, HealthIndicatorComponent],
  template: `
    <div class="flex min-h-dvh">
      <nav class="flex w-56 flex-none flex-col border-r border-line px-3 pb-4 pt-5">
        <a routerLink="/dashboard" class="px-2.5 pb-5 font-serif text-xl font-semibold">JAE</a>
        <a
          routerLink="/dashboard"
          routerLinkActive="bg-accent-soft text-accent-text font-semibold"
          class="rounded-control px-2.5 py-1.5 text-sm font-medium text-muted hover:bg-raised"
        >
          Dashboard
        </a>
        @for (group of groups; track group.label) {
          <p class="mb-1 mt-4 px-2.5 text-[10.5px] font-semibold uppercase tracking-widest text-muted/75">
            {{ group.label }}
          </p>
          @for (item of group.items; track item.path) {
            <a
              [routerLink]="item.path"
              routerLinkActive="bg-accent-soft text-accent-text font-semibold"
              class="rounded-control px-2.5 py-1.5 text-sm font-medium text-muted hover:bg-raised"
            >
              {{ item.label }}
            </a>
          }
        }
        <div class="flex-1"></div>
        <div class="flex flex-col gap-1.5 border-t border-line px-2.5 pt-3 text-xs text-muted">
          <jae-health-indicator />
          <span>Next batch <span class="font-mono text-ink">—</span></span>
          <span>AI spend <span class="font-mono text-ink">$0.00</span> / mo</span>
          <a
            routerLink="/settings"
            routerLinkActive="text-accent-text"
            class="pt-1 font-medium hover:text-ink"
          >
            Settings
          </a>
        </div>
      </nav>
      <main class="min-w-0 flex-1 px-8 py-7">
        <router-outlet />
      </main>
    </div>
  `,
})
export class ShellComponent {
  protected readonly groups = NAV_GROUPS;
}
