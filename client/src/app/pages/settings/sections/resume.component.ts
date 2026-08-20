/**
 * Settings > Resume section — dedicated editor for the user's resume text,
 * saved via the same profile endpoint as the Profile section (facts untouched).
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
  imports: [TextAreaComponent, ButtonComponent, CardComponent, SkeletonComponent, StructuredProfileComponent],
  templateUrl: './resume.component.html',
})
export class ResumeSectionComponent {
  private readonly api = inject(SettingsCoreService);
  private facts = '';
  readonly resumeText = signal('');
  readonly loading = signal(true);
  readonly saving = signal(false);
  readonly saved = signal(false);

  constructor() {
    this.api.getProfile().subscribe((profile) => {
      this.facts = profile.facts ?? '';
      this.resumeText.set(profile.resume_text ?? '');
      this.loading.set(false);
    });
  }

  async save(): Promise<void> {
    this.saving.set(true);
    this.saved.set(false);
    try {
      const profile = await firstValueFrom(
        this.api.putProfile({ body: { facts: this.facts, resume_text: this.resumeText() } }),
      );
      this.facts = profile.facts ?? '';
      this.resumeText.set(profile.resume_text ?? '');
      this.saved.set(true);
    } finally {
      this.saving.set(false);
    }
  }
}
