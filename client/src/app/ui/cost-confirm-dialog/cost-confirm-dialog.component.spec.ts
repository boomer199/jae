/** Unit test for CostConfirmDialogComponent — verifies the spend message, and that Confirm/Cancel
 * emit the expected outputs without performing any HTTP call themselves. */
import { TestBed } from '@angular/core/testing';
import { CostConfirmDialogComponent } from './cost-confirm-dialog.component';

describe('CostConfirmDialogComponent', () => {
  function setup() {
    const fixture = TestBed.createComponent(CostConfirmDialogComponent);
    fixture.componentRef.setInput('open', true);
    fixture.componentRef.setInput('count', 12);
    fixture.componentRef.setInput('model', 'claude-haiku-4-5');
    fixture.componentRef.setInput('costUsd', 0.08);
    fixture.detectChanges();
    return fixture;
  }

  it('renders the cost-confirm message', () => {
    const fixture = setup();
    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).toContain('Score ≈12 on claude-haiku-4-5, est $0.08 — runs on your key.');
  });

  it('emits confirmed when Confirm is clicked', () => {
    const fixture = setup();
    let confirmed = false;
    fixture.componentInstance.confirmed.subscribe(() => (confirmed = true));
    const buttons = Array.from((fixture.nativeElement as HTMLElement).querySelectorAll('button'));
    buttons.find((b) => b.textContent?.trim() === 'Confirm')?.dispatchEvent(new Event('click'));
    expect(confirmed).toBe(true);
  });

  it('emits cancelled when Cancel is clicked and does not render when closed', () => {
    const fixture = setup();
    let cancelled = false;
    fixture.componentInstance.cancelled.subscribe(() => (cancelled = true));
    const buttons = Array.from((fixture.nativeElement as HTMLElement).querySelectorAll('button'));
    buttons.find((b) => b.textContent?.trim() === 'Cancel')?.dispatchEvent(new Event('click'));
    expect(cancelled).toBe(true);

    fixture.componentRef.setInput('open', false);
    fixture.detectChanges();
    expect((fixture.nativeElement as HTMLElement).querySelector('[role="alertdialog"]')).toBeNull();
  });
});
