/**
 * Settings > Profile section — edits the user's freeform facts and resume text
 * used to ground scoring/drafting prompts.
 */
import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { SettingsCoreService } from '../../../api/services/settings-core.service';
import { TextAreaComponent } from '../../../ui/text-area/text-area.component';
import { ButtonComponent } from '../../../ui/button/button.component';
import { CardComponent } from '../../../ui/card/card.component';
import { SkeletonComponent } from '../../../ui/skeleton/skeleton.component';

@Component({
  selector: 'jae-settings-profile',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [TextAreaComponent, ButtonComponent, CardComponent, SkeletonComponent],
  templateUrl: './profile.component.html',
})
export class ProfileSectionComponent {
  private readonly api = inject(SettingsCoreService);
  readonly facts = signal('');
  readonly resumeText = signal('');
  readonly loading = signal(true);
  readonly saving = signal(false);
  readonly saved = signal(false);

  constructor() {
    this.api.getProfile().subscribe((profile) => {
      this.facts.set(profile.facts ?? '');
      this.resumeText.set(profile.resume_text ?? '');
      this.loading.set(false);
    });
  }

  async save(): Promise<void> {
    this.saving.set(true);
    this.saved.set(false);
    try {
      const profile = await firstValueFrom(
        this.api.putProfile({ body: { facts: this.facts(), resume_text: this.resumeText() } }),
      );
      this.facts.set(profile.facts ?? '');
      this.resumeText.set(profile.resume_text ?? '');
      this.saved.set(true);
    } finally {
      this.saving.set(false);
    }
  }
}
