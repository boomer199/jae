/**
 * Settings > AI provider section — pick the AI provider (Anthropic/OpenAI/xAI), set/validate the
 * Fernet-encrypted BYO key against that provider, and choose scoring/drafting models per provider.
 */
import {
  ChangeDetectionStrategy,
  Component,
  computed,
  effect,
  inject,
  signal,
  untracked,
} from '@angular/core';
import { firstValueFrom, forkJoin } from 'rxjs';
import { SettingsCoreService } from '../../../api/services/settings-core.service';
import { ApiKeyStatus } from '../../../api/models/api-key-status';
import { Models } from '../../../api/models/models';
import { ProviderInfo } from '../../../api/models/provider-info';
import { Validation } from '../../../api/models/validation';
import { TextFieldComponent } from '../../../ui/text-field/text-field.component';
import { SelectComponent, SelectOption } from '../../../ui/select/select.component';
import { ButtonComponent } from '../../../ui/button/button.component';
import { CardComponent } from '../../../ui/card/card.component';
import { SkeletonComponent } from '../../../ui/skeleton/skeleton.component';

@Component({
  selector: 'jae-settings-anthropic',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [TextFieldComponent, SelectComponent, ButtonComponent, CardComponent, SkeletonComponent],
  templateUrl: './anthropic.component.html',
})
export class AnthropicSectionComponent {
  private readonly api = inject(SettingsCoreService);

  readonly loading = signal(true);
  readonly status = signal<ApiKeyStatus | null>(null);
  readonly maskedKey = computed(() => {
    const s = this.status();
    return s?.configured && s.last4 ? `…${s.last4}` : null;
  });

  readonly newKey = signal('');
  readonly savingKey = signal(false);
  readonly validating = signal(false);
  readonly validation = signal<Validation | null>(null);

  readonly providers = signal<ProviderInfo[]>([]);
  readonly provider = signal('anthropic');
  readonly providerOptions = computed<SelectOption[]>(() =>
    this.providers().map((p) => ({ value: p.key ?? '', label: p.label ?? (p.key ?? '') })),
  );
  // The selected provider's model menu — switching provider repopulates the model dropdowns.
  readonly providerModels = computed<string[]>(
    () => this.providers().find((p) => p.key === this.provider())?.models ?? [],
  );
  readonly modelOptions = computed<SelectOption[]>(() =>
    this.providerModels().map((id) => ({ value: id, label: id })),
  );

  readonly scoringModel = signal('');
  readonly draftingModel = signal('');
  readonly savingModels = signal(false);
  readonly modelsSaved = signal(false);

  constructor() {
    forkJoin({ status: this.api.getApiKey(), models: this.api.getModels() }).subscribe(
      ({ status, models }) => {
        this.status.set(status);
        this.providers.set(models.providers ?? []);
        this.provider.set(models.provider ?? status.provider ?? 'anthropic');
        this.scoringModel.set(models.default_model_scoring);
        this.draftingModel.set(models.default_model_drafting);
        this.loading.set(false);
      },
    );

    // When the provider (and thus its model menu) changes, keep the model selections valid: reset
    // any selection that isn't offered by the current provider to that provider's first model.
    effect(() => {
      const models = this.providerModels();
      if (models.length === 0) return;
      untracked(() => {
        if (!models.includes(this.scoringModel())) this.scoringModel.set(models[0]);
        if (!models.includes(this.draftingModel())) this.draftingModel.set(models[1] ?? models[0]);
      });
    });
  }

  async saveKey(): Promise<void> {
    const key = this.newKey().trim();
    if (!key) return;
    this.savingKey.set(true);
    this.validation.set(null);
    try {
      const result = await firstValueFrom(
        this.api.putApiKey({ body: { key, provider: this.provider() as ProviderId } }),
      );
      this.status.set({
        configured: result.configured,
        last4: result.last4,
        provider: result.provider,
      });
      this.newKey.set('');
      // Switching provider server-side resets the default models — reload so the UI reflects them.
      const models = await firstValueFrom(this.api.getModels());
      this.provider.set(models.provider ?? this.provider());
      this.scoringModel.set(models.default_model_scoring);
      this.draftingModel.set(models.default_model_drafting);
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
            default_model_scoring: scoring as Models['default_model_scoring'],
            default_model_drafting: drafting as Models['default_model_drafting'],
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

type ProviderId = 'anthropic' | 'openai' | 'xai' | 'google' | 'deepseek';
