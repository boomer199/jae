/**
 * Settings > Candidate Profile section — the candidate's free-form facts ("about you" / extra
 * info) plus the structured profile. The base résumé itself lives under Application materials;
 * its text is extracted from that upload when materials are generated (no pasted copy here).
 */
import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { SettingsCoreService } from '../../../api/services/settings-core.service';
import { TextAreaComponent } from '../../../ui/text-area/text-area.component';
import { ButtonComponent } from '../../../ui/button/button.component';
import { CardComponent } from '../../../ui/card/card.component';
import { SkeletonComponent } from '../../../ui/skeleton/skeleton.component';
import { StructuredProfileComponent } from './structured-profile.component';

@Component({
  selector: 'jae-settings-resume',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    TextAreaComponent,
    ButtonComponent,
    CardComponent,
    SkeletonComponent,
    StructuredProfileComponent,
  ],
  templateUrl: './resume.component.html',
})
export class ResumeSectionComponent {
  private readonly api = inject(SettingsCoreService);
  readonly facts = signal('');
  readonly loading = signal(true);
  readonly saving = signal(false);
  readonly saved = signal(false);

  constructor() {
    this.api.getProfile().subscribe((profile) => {
      this.facts.set(profile.facts ?? '');
      this.loading.set(false);
    });
  }

  async save(): Promise<void> {
    this.saving.set(true);
    this.saved.set(false);
    try {
      // Partial update: only "facts" — the structured-profile editor below saves its own slice.
      const profile = await firstValueFrom(this.api.putProfile({ body: { facts: this.facts() } }));
      this.facts.set(profile.facts ?? '');
      this.saved.set(true);
    } finally {
      this.saving.set(false);
    }
  }
}
