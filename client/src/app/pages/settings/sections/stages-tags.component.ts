/**
 * Settings > Stages & tags section — CRUD UI for the user's pipeline stages
 * (grouped open/interview/offer/closed) and free-form tags-not-stages labels.
 */
import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { firstValueFrom, forkJoin } from 'rxjs';
import { SettingsConfigService } from '../../../api/services/settings-config.service';
import { Stage } from '../../../api/models/stage';
import { Tag } from '../../../api/models/tag';
import { TextFieldComponent } from '../../../ui/text-field/text-field.component';
import { SelectComponent, SelectOption } from '../../../ui/select/select.component';
import { ButtonComponent } from '../../../ui/button/button.component';
import { TagComponent } from '../../../ui/tag/tag.component';
import { CardComponent } from '../../../ui/card/card.component';
import { SkeletonComponent } from '../../../ui/skeleton/skeleton.component';

const slugify = (label: string): string =>
  label
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '');

const GROUP_OPTIONS: SelectOption[] = [
  { value: 'open', label: 'Open' },
  { value: 'interview', label: 'Interview' },
  { value: 'offer', label: 'Offer' },
  { value: 'closed', label: 'Closed' },
];

@Component({
  selector: 'jae-settings-stages-tags',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    TextFieldComponent,
    SelectComponent,
    ButtonComponent,
    TagComponent,
    CardComponent,
    SkeletonComponent,
    FormsModule,
  ],
  templateUrl: './stages-tags.component.html',
})
export class StagesTagsSectionComponent {
  private readonly api = inject(SettingsConfigService);

  readonly loading = signal(true);
  readonly groupOptions = GROUP_OPTIONS;

  readonly stages = signal<Stage[]>([]);
  readonly newStageName = signal('');
  readonly newStageGroup = signal('open');
  readonly addingStage = signal(false);
  readonly editingStageId = signal<number | null>(null);
  readonly editStageLabel = signal('');

  readonly tags = signal<Tag[]>([]);
  readonly newTagName = signal('');
  readonly newTagColor = signal('#6E5DE7');
  readonly addingTag = signal(false);
  readonly editingTagId = signal<number | null>(null);
  readonly editTagName = signal('');
  readonly editTagColor = signal('#6E5DE7');

  constructor() {
    forkJoin({ stages: this.api.listStages(), tags: this.api.listTags() }).subscribe(
      ({ stages, tags }) => {
        this.stages.set(stages);
        this.tags.set(tags);
        this.loading.set(false);
      },
    );
  }

  async addStage(): Promise<void> {
    const name = this.newStageName().trim();
    if (!name) return;
    this.addingStage.set(true);
    try {
      const created = await firstValueFrom(
        this.api.createStage({
          body: { key: slugify(name), display_name: name, group: this.newStageGroup() as Stage['group'] },
        }),
      );
      this.stages.update((list) => [...list, created]);
      this.newStageName.set('');
    } finally {
      this.addingStage.set(false);
    }
  }

  startStageRename(stage: Stage): void {
    this.editingStageId.set(stage.id ?? null);
    this.editStageLabel.set(stage.display_name);
  }

  cancelStageRename(): void {
    this.editingStageId.set(null);
  }

  async saveStageRename(id: number): Promise<void> {
    const label = this.editStageLabel().trim();
    if (!label) return;
    const updated = await firstValueFrom(
      this.api.updateStage({ item_id: id, body: { display_name: label } }),
    );
    this.stages.update((list) => list.map((s) => (s.id === id ? updated : s)));
    this.editingStageId.set(null);
  }

  async removeStage(id: number): Promise<void> {
    await firstValueFrom(this.api.deleteStage({ item_id: id }));
    this.stages.update((list) => list.filter((s) => s.id !== id));
  }

  async moveStageUp(index: number): Promise<void> {
    if (index === 0) return;
    const list = [...this.stages()];
    [list[index - 1], list[index]] = [list[index], list[index - 1]];
    await this.persistStageOrder(list);
  }

  async moveStageDown(index: number): Promise<void> {
    const list = [...this.stages()];
    if (index === list.length - 1) return;
    [list[index], list[index + 1]] = [list[index + 1], list[index]];
    await this.persistStageOrder(list);
  }

  private async persistStageOrder(list: Stage[]): Promise<void> {
    this.stages.set(list);
    const ordered_ids = list.map((s) => s.id!);
    const updated = await firstValueFrom(this.api.reorderStages({ body: { ordered_ids } }));
    this.stages.set(updated);
  }

  async addTag(): Promise<void> {
    const name = this.newTagName().trim();
    if (!name) return;
    this.addingTag.set(true);
    try {
      const created = await firstValueFrom(
        this.api.createTag({ body: { name, color: this.newTagColor() } }),
      );
      this.tags.update((list) => [...list, created]);
      this.newTagName.set('');
    } finally {
      this.addingTag.set(false);
    }
  }

  startTagEdit(tag: Tag): void {
    this.editingTagId.set(tag.id ?? null);
    this.editTagName.set(tag.name);
    this.editTagColor.set(tag.color ?? '#6E5DE7');
  }

  cancelTagEdit(): void {
    this.editingTagId.set(null);
  }

  async saveTagEdit(id: number): Promise<void> {
    const name = this.editTagName().trim();
    if (!name) return;
    const updated = await firstValueFrom(
      this.api.updateTag({ item_id: id, body: { name, color: this.editTagColor() } }),
    );
    this.tags.update((list) => list.map((t) => (t.id === id ? updated : t)));
    this.editingTagId.set(null);
  }

  async removeTag(id: number): Promise<void> {
    await firstValueFrom(this.api.deleteTag({ item_id: id }));
    this.tags.update((list) => list.filter((t) => t.id !== id));
  }
}
