/** Admin console page — the owner's single screen for system stats, user management (toggle
 * admin / enable-disable), source health toggles, and the reused pending source-suggestion queue.
 * Every action calls an admin-gated /api/admin endpoint (or the existing source-suggestion ones). */
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { DatePipe } from '@angular/common';
import { Router } from '@angular/router';
import { AuthStore } from '../../auth/auth.service';
import { AdminService } from '../../api/services/admin.service';
import { SourceSuggestionsService } from '../../api/services/source-suggestions.service';
import { AdminUser } from '../../api/models/admin-user';
import { AdminStats } from '../../api/models/admin-stats';
import { AdminSource } from '../../api/models/admin-source';
import { SourceSuggestion } from '../../api/models/source-suggestion';
import { ButtonComponent } from '../../ui/button/button.component';
import { StatTileComponent } from '../../ui/stat-tile/stat-tile.component';
import { SkeletonComponent } from '../../ui/skeleton/skeleton.component';
import { EmptyStateComponent } from '../../ui/empty-state/empty-state.component';
import { TagComponent } from '../../ui/tag/tag.component';
import { SelectComponent, SelectOption } from '../../ui/select/select.component';
import { TextFieldComponent } from '../../ui/text-field/text-field.component';

interface StatTile {
  label: string;
  value: string;
}

/** Known ATS source types an admin can map a company request onto at approval. */
const SOURCE_TYPE_OPTIONS = ['greenhouse', 'lever', 'ashby', 'workday', 'smartrecruiters', 'gem'];

@Component({
  selector: 'jae-admin',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    DatePipe,
    ButtonComponent,
    StatTileComponent,
    SkeletonComponent,
    EmptyStateComponent,
    TagComponent,
    SelectComponent,
    TextFieldComponent,
  ],
  templateUrl: './admin.component.html',
})
export class AdminComponent {
  private readonly api = inject(AdminService);
  private readonly suggestions = inject(SourceSuggestionsService);
  private readonly auth = inject(AuthStore);
  private readonly router = inject(Router);

  readonly stats = signal<AdminStats | null>(null);
  readonly users = signal<AdminUser[]>([]);
  readonly sources = signal<AdminSource[]>([]);
  readonly pending = signal<SourceSuggestion[]>([]);
  readonly error = signal<string | null>(null);
  readonly busy = signal(false);
  readonly loading = signal(true);

  /** Placeholder slots so the stat row can render skeleton tiles before the first payload lands. */
  readonly statPlaceholders = Array.from({ length: 8 }, (_, i) => i);

  // Per-request approval mapping the admin fills in before approving (keyed by suggestion id).
  readonly sourceTypeSelectOptions: SelectOption[] = [
    { value: '', label: 'Select type…' },
    ...SOURCE_TYPE_OPTIONS.map((t) => ({ value: t, label: t })),
  ];
  readonly mapType = signal<Record<number, string>>({});
  readonly mapKey = signal<Record<number, string>>({});
  readonly mapLabel = signal<Record<number, string>>({});

  constructor() {
    this.loadAll();
  }

  private loadAll(): void {
    this.loading.set(true);
    let remaining = 4;
    const settle = (): void => {
      if (--remaining === 0) this.loading.set(false);
    };
    this.api.adminGetStats().subscribe({
      next: (s) => this.stats.set(s),
      error: () => {
        this.error.set("Couldn't load admin data.");
        settle();
      },
      complete: settle,
    });
    this.api.adminListUsers().subscribe({ next: (u) => this.users.set(u), error: settle, complete: settle });
    this.api
      .adminListSources()
      .subscribe({ next: (s) => this.sources.set(s), error: settle, complete: settle });
    this.suggestions
      .listPendingSourceSuggestions()
      .subscribe({ next: (p) => this.pending.set(p), error: settle, complete: settle });
  }

  readonly statTiles = computed<StatTile[]>(() => {
    const s = this.stats();
    if (!s) return [];
    return [
      { label: 'Users', value: String(s.total_users ?? 0) },
      { label: 'Active', value: String(s.active_users ?? 0) },
      { label: 'Admins', value: String(s.admin_users ?? 0) },
      { label: 'Catalog jobs', value: String(s.total_jobs ?? 0) },
      { label: 'Active sources', value: String(s.active_sources ?? 0) },
      { label: 'Applications', value: String(s.total_applications ?? 0) },
      { label: 'Notifications', value: String(s.total_notifications ?? 0) },
      { label: 'AI spend', value: `$${(s.total_ai_spend_usd ?? 0).toFixed(2)}` },
    ];
  });

  toggleAdmin(user: AdminUser): void {
    if (this.busy() || user.id == null) return;
    this.busy.set(true);
    this.error.set(null);
    this.api
      .adminSetUserAdmin({ user_id: user.id, body: { is_admin: !user.is_admin } })
      .subscribe({
        next: (updated) => this.replaceUser(updated),
        error: (e) => this.fail(e),
      });
  }

  toggleActive(user: AdminUser): void {
    if (this.busy() || user.id == null) return;
    this.busy.set(true);
    this.error.set(null);
    this.api
      .adminSetUserActive({ user_id: user.id, body: { is_active: !user.is_active } })
      .subscribe({
        next: (updated) => this.replaceUser(updated),
        error: (e) => this.fail(e),
      });
  }

  /** Permanently delete a user and all their data (with a confirm). */
  deleteUser(user: AdminUser): void {
    if (this.busy() || user.id == null) return;
    if (!confirm(`Permanently delete ${user.email} and all their data? This cannot be undone.`)) {
      return;
    }
    this.busy.set(true);
    this.error.set(null);
    this.api.adminDeleteUser({ user_id: user.id }).subscribe({
      next: () => {
        this.users.update((list) => list.filter((u) => u.id !== user.id));
        this.busy.set(false);
      },
      error: (e) => this.fail(e),
    });
  }

  /** "View as": start impersonating this user and open their dashboard. */
  async impersonate(user: AdminUser): Promise<void> {
    if (this.busy() || user.id == null || !user.email) return;
    this.busy.set(true);
    this.error.set(null);
    try {
      await this.auth.impersonate(user.id, user.email);
      await this.router.navigateByUrl('/dashboard');
    } catch (e) {
      this.fail(e);
    } finally {
      this.busy.set(false);
    }
  }

  toggleSource(source: AdminSource): void {
    if (this.busy() || source.id == null) return;
    this.busy.set(true);
    this.error.set(null);
    this.api
      .adminSetSourceActive({ source_id: source.id, body: { is_active: !source.is_active } })
      .subscribe({
        next: (updated) =>
          this.sources.update((rows) => rows.map((r) => (r.id === updated.id ? updated : r))),
        error: () => this.fail(null),
        complete: () => this.busy.set(false),
      });
  }

  mapTypeOf(id: number): string {
    return this.mapType()[id] ?? '';
  }

  mapKeyOf(id: number): string {
    return this.mapKey()[id] ?? '';
  }

  mapLabelOf(id: number): string {
    return this.mapLabel()[id] ?? '';
  }

  setMapType(id: number, value: string): void {
    this.mapType.update((m) => ({ ...m, [id]: value }));
  }

  setMapKey(id: number, value: string): void {
    this.mapKey.update((m) => ({ ...m, [id]: value }));
  }

  setMapLabel(id: number, value: string): void {
    this.mapLabel.update((m) => ({ ...m, [id]: value }));
  }

  canApprove(id: number): boolean {
    return this.mapTypeOf(id).length > 0 && this.mapKeyOf(id).trim().length > 0;
  }

  approve(item: SourceSuggestion): void {
    const id = item.id;
    if (this.busy() || id == null || !this.canApprove(id)) return;
    this.busy.set(true);
    this.suggestions
      .approveSourceSuggestion({
        suggestion_id: id,
        body: {
          source_type: this.mapTypeOf(id),
          key: this.mapKeyOf(id).trim(),
          label: this.mapLabelOf(id).trim() || undefined,
        },
      })
      .subscribe({
        next: () => this.dropPending(id),
        error: (e) => this.failApprove(e),
        complete: () => this.busy.set(false),
      });
  }

  private failApprove(err: unknown): void {
    const status = (err as { status?: number } | null)?.status;
    this.error.set(
      status === 409
        ? 'That source is already in the catalog.'
        : status === 422
          ? 'Unknown source type — pick a supported ATS.'
          : 'That approval failed.',
    );
    this.busy.set(false);
  }

  reject(item: SourceSuggestion): void {
    if (this.busy() || item.id == null) return;
    const note = window.prompt('Optional note for the rejection (leave blank to skip):');
    if (note === null) return;
    this.busy.set(true);
    this.suggestions
      .rejectSourceSuggestion({ suggestion_id: item.id, body: { note: note.trim() || undefined } })
      .subscribe({
        next: () => this.dropPending(item.id!),
        error: () => this.fail(null),
        complete: () => this.busy.set(false),
      });
  }

  private replaceUser(updated: AdminUser): void {
    this.users.update((rows) =>
      rows.map((r) => (r.id === updated.id ? { ...r, ...updated } : r)),
    );
    this.busy.set(false);
    this.api.adminGetStats().subscribe({ next: (s) => this.stats.set(s) });
  }

  private dropPending(id: number): void {
    this.pending.update((rows) => rows.filter((r) => r.id !== id));
  }

  private fail(err: unknown): void {
    const status = (err as { status?: number } | null)?.status;
    this.error.set(
      status === 409 ? 'That change was refused (last admin or own account).' : 'That change failed.',
    );
    this.busy.set(false);
    // Re-sync from the server so the UI reflects the true state after a refused change.
    this.api.adminListUsers().subscribe({ next: (u) => this.users.set(u) });
  }
}
