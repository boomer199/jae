import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { SettingsCoreService } from '../../../api/services/settings-core.service';
import { TextAreaComponent } from '../../../ui/text-area/text-area.component';
import { ButtonComponent } from '../../../ui/button/button.component';

@Component({
  selector: 'jae-settings-resume',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [TextAreaComponent, ButtonComponent],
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
    void this.load();
  }

  private async load(): Promise<void> {
    const profile = await firstValueFrom(this.api.getProfile());
    this.facts = profile.facts ?? '';
    this.resumeText.set(profile.resume_text ?? '');
    this.loading.set(false);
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
