/**
 * Settings > Writing samples section — CRUD UI for the user's saved cover
 * letter/outreach/bio samples that ground drafting output in their voice.
 */
import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { SettingsConfigService } from '../../../api/services/settings-config.service';
import { WritingSample } from '../../../api/models/writing-sample';
import { TextFieldComponent } from '../../../ui/text-field/text-field.component';
import { TextAreaComponent } from '../../../ui/text-area/text-area.component';
import { SelectComponent, SelectOption } from '../../../ui/select/select.component';
import { ButtonComponent } from '../../../ui/button/button.component';
import { CardComponent } from '../../../ui/card/card.component';
import { TagComponent } from '../../../ui/tag/tag.component';
import { SkeletonComponent } from '../../../ui/skeleton/skeleton.component';

const KIND_OPTIONS: SelectOption[] = [
  { value: 'cover_letter', label: 'Cover letter' },
  { value: 'outreach', label: 'Outreach' },
  { value: 'bio', label: 'Bio' },
];

@Component({
  selector: 'jae-settings-writing-samples',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    TextFieldComponent,
    TextAreaComponent,
    SelectComponent,
    ButtonComponent,
    CardComponent,
    TagComponent,
    SkeletonComponent,
  ],
  templateUrl: './writing-samples.component.html',
})
export class WritingSamplesSectionComponent {
  private readonly api = inject(SettingsConfigService);

  readonly kindOptions = KIND_OPTIONS;
  readonly samples = signal<WritingSample[]>([]);
  readonly loading = signal(true);

  readonly newKind = signal('cover_letter');
  readonly newTitle = signal('');
  readonly newBody = signal('');
  readonly adding = signal(false);

  readonly editingId = signal<number | null>(null);
  readonly editKind = signal('cover_letter');
  readonly editTitle = signal('');
  readonly editBody = signal('');
  readonly savingEdit = signal(false);

  constructor() {
    this.api.listWritingSamples().subscribe((samples) => {
      this.samples.set(samples);
      this.loading.set(false);
    });
  }

  async add(): Promise<void> {
    const title = this.newTitle().trim();
    if (!title) return;
    this.adding.set(true);
    try {
      const created = await firstValueFrom(
        this.api.createWritingSample({
          body: { kind: this.newKind() as WritingSample['kind'], title, body: this.newBody() },
        }),
      );
      this.samples.update((list) => [...list, created]);
      this.newTitle.set('');
      this.newBody.set('');
    } finally {
      this.adding.set(false);
    }
  }

  startEdit(sample: WritingSample): void {
    this.editingId.set(sample.id ?? null);
    this.editKind.set(sample.kind);
    this.editTitle.set(sample.title);
    this.editBody.set(sample.body ?? '');
  }

  kindLabel(kind: string): string {
    return this.kindOptions.find((o) => o.value === kind)?.label ?? kind;
  }

  cancelEdit(): void {
    this.editingId.set(null);
  }

  async saveEdit(id: number): Promise<void> {
    const title = this.editTitle().trim();
    if (!title) return;
    this.savingEdit.set(true);
    try {
      const updated = await firstValueFrom(
        this.api.updateWritingSample({
          item_id: id,
          body: { kind: this.editKind() as WritingSample['kind'], title, body: this.editBody() },
        }),
      );
      this.samples.update((list) => list.map((s) => (s.id === id ? updated : s)));
      this.editingId.set(null);
    } finally {
      this.savingEdit.set(false);
    }
  }

  async remove(id: number): Promise<void> {
    await firstValueFrom(this.api.deleteWritingSample({ item_id: id }));
    this.samples.update((list) => list.filter((s) => s.id !== id));
  }
}
