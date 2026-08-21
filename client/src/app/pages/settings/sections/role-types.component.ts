/**
 * Settings > Role types section — CRUD UI for the user's job-role-type
 * config (label + auto-slugified key) used to scope job search/scoring.
 */
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { SettingsConfigService } from '../../../api/services/settings-config.service';
import { RoleType } from '../../../api/models/role-type';
import { ROLE_TYPE_PRESETS, RoleTypePreset } from '../../role-type-presets';
import { TextFieldComponent } from '../../../ui/text-field/text-field.component';
import { ButtonComponent } from '../../../ui/button/button.component';
import { CardComponent } from '../../../ui/card/card.component';
import { SkeletonComponent } from '../../../ui/skeleton/skeleton.component';

const slugify = (label: string): string =>
  label
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '');

@Component({
  selector: 'jae-settings-role-types',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [TextFieldComponent, ButtonComponent, CardComponent, SkeletonComponent],
  templateUrl: './role-types.component.html',
})
export class RoleTypesSectionComponent {
  private readonly api = inject(SettingsConfigService);

  readonly roleTypes = signal<RoleType[]>([]);
  readonly loading = signal(true);

  readonly newLabel = signal('');
  readonly adding = signal(false);

  /** Quick-add presets the user hasn't already added (matched by key or case-insensitive name). */
  readonly presetOptions = computed<RoleTypePreset[]>(() => {
    const have = new Set(
      this.roleTypes().flatMap((r) => [r.key, r.display_name?.toLowerCase()].filter(Boolean)),
    );
    return ROLE_TYPE_PRESETS.filter((p) => !have.has(p.key) && !have.has(p.label.toLowerCase()));
  });

  readonly editingId = signal<number | null>(null);
  readonly editLabel = signal('');
  readonly savingEdit = signal(false);

  constructor() {
    this.api.listRoleTypes().subscribe((roleTypes) => {
      this.roleTypes.set(roleTypes);
      this.loading.set(false);
    });
  }

  async add(): Promise<void> {
    const label = this.newLabel().trim();
    if (!label) return;
    this.adding.set(true);
    try {
      const created = await firstValueFrom(
        this.api.createRoleType({ body: { key: slugify(label), display_name: label } }),
      );
      this.roleTypes.update((list) => [...list, created]);
      this.newLabel.set('');
    } finally {
      this.adding.set(false);
    }
  }

  /** One-tap add of a preset role type (from the shared cross-industry list). */
  async addPreset(preset: RoleTypePreset): Promise<void> {
    this.adding.set(true);
    try {
      const created = await firstValueFrom(
        this.api.createRoleType({ body: { key: preset.key, display_name: preset.label } }),
      );
      this.roleTypes.update((list) => [...list, created]);
    } finally {
      this.adding.set(false);
    }
  }

  async toggleActive(role: RoleType): Promise<void> {
    const updated = await firstValueFrom(
      this.api.updateRoleType({ item_id: role.id!, body: { is_active: !role.is_active } }),
    );
    this.roleTypes.update((list) => list.map((r) => (r.id === role.id ? updated : r)));
  }

  startRename(role: RoleType): void {
    this.editingId.set(role.id ?? null);
    this.editLabel.set(role.display_name);
  }

  cancelEdit(): void {
    this.editingId.set(null);
  }

  async saveRename(id: number): Promise<void> {
    const label = this.editLabel().trim();
    if (!label) return;
    this.savingEdit.set(true);
    try {
      const updated = await firstValueFrom(
        this.api.updateRoleType({ item_id: id, body: { display_name: label } }),
      );
      this.roleTypes.update((list) => list.map((r) => (r.id === id ? updated : r)));
      this.editingId.set(null);
    } finally {
      this.savingEdit.set(false);
    }
  }

  async remove(id: number): Promise<void> {
    await firstValueFrom(this.api.deleteRoleType({ item_id: id }));
    this.roleTypes.update((list) => list.filter((r) => r.id !== id));
  }
}
