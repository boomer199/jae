/**
 * Settings > Anthropic section — lets the user set/validate their Fernet-encrypted
 * API key (zero-cost check via models.list) and pick scoring/drafting models.
 */
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { firstValueFrom, forkJoin } from 'rxjs';
import { SettingsCoreService } from '../../../api/services/settings-core.service';
import { ApiKeyStatus } from '../../../api/models/api-key-status';
import { Validation } from '../../../api/models/validation';
import { TextFieldComponent } from '../../../ui/text-field/text-field.component';
import { SelectComponent, SelectOption } from '../../../ui/select/select.component';
import { ButtonComponent } from '../../../ui/button/button.component';

type ModelId = 'claude-haiku-4-5' | 'claude-sonnet-5' | 'claude-opus-4-8';

@Component({
  selector: 'jae-settings-anthropic',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [TextFieldComponent, SelectComponent, ButtonComponent],
  templateUrl: './anthropic.component.html',
})
export class AnthropicSectionComponent {
  private readonly api = inject(SettingsCoreService);

  readonly loading = signal(true);
  readonly status = signal<ApiKeyStatus | null>(null);
  readonly maskedKey = computed(() => {
    const s = this.status();
    return s?.configured && s.last4 ? `sk-ant-…${s.last4}` : null;
  });

  readonly newKey = signal('');
  readonly savingKey = signal(false);
  readonly validating = signal(false);
  readonly validation = signal<Validation | null>(null);

  readonly modelOptions = signal<SelectOption[]>([]);
  readonly scoringModel = signal('');
  readonly draftingModel = signal('');
  readonly savingModels = signal(false);
  readonly modelsSaved = signal(false);

  constructor() {
    forkJoin({ status: this.api.getApiKey(), models: this.api.getModels() }).subscribe(
      ({ status, models }) => {
        this.status.set(status);
        this.modelOptions.set((models.choices ?? []).map((id) => ({ value: id, label: id })));
        this.scoringModel.set(models.default_model_scoring);
        this.draftingModel.set(models.default_model_drafting);
        this.loading.set(false);
      },
    );
  }

  async saveKey(): Promise<void> {
    const key = this.newKey().trim();
    if (!key) return;
    this.savingKey.set(true);
    this.validation.set(null);
    try {
      const result = await firstValueFrom(this.api.putApiKey({ body: { key } }));
      this.status.set({ configured: result.configured, last4: result.last4 });
      this.newKey.set('');
    } finally {
      this.savingKey.set(false);
    }
  }

  async validateKey(): Promise<void> {
    this.validating.set(true);
    try {
      const result = await firstValueFrom(this.api.validateApiKey());
      this.validation.set(result);
    } finally {
      this.validating.set(false);
    }
  }

  async saveModels(): Promise<void> {
    const scoring = this.scoringModel();
    const drafting = this.draftingModel();
    if (!scoring || !drafting) return;
    this.savingModels.set(true);
    this.modelsSaved.set(false);
    try {
      const result = await firstValueFrom(
        this.api.putModels({
          body: {
            default_model_scoring: scoring as ModelId,
            default_model_drafting: drafting as ModelId,
          },
        }),
      );
      this.scoringModel.set(result.default_model_scoring);
      this.draftingModel.set(result.default_model_drafting);
      this.modelsSaved.set(true);
    } finally {
      this.savingModels.set(false);
    }
  }
}
