/** Light-minimal reusable spend gate — modal confirming any paid API call ("Score ≈N on {model},
 * est $X — runs on your key.") per CLAUDE.md hard rule #2; Confirm/Cancel emit, no HTTP inside. */
import { ChangeDetectionStrategy, Component, computed, input, output } from '@angular/core';
import { ButtonComponent } from '../button/button.component';

@Component({
  selector: 'jae-cost-confirm-dialog',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ButtonComponent],
  templateUrl: './cost-confirm-dialog.component.html',
})
export class CostConfirmDialogComponent {
  readonly open = input.required<boolean>();
  readonly actionLabel = input('Score');
  readonly count = input(0);
  readonly model = input('');
  readonly costUsd = input(0);

  readonly confirmed = output<void>();
  readonly cancelled = output<void>();

  protected readonly message = computed(
    () => `${this.actionLabel()} ≈${this.count()} on ${this.model()}, est $${this.costUsd().toFixed(2)} — runs on your key.`,
  );

  protected confirm(): void {
    this.confirmed.emit();
  }

  protected cancel(): void {
    this.cancelled.emit();
  }
}
