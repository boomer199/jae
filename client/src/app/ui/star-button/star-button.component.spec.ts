/** Unit tests for StarButtonComponent — aria-label reflects favorited state, click emits toggle
 * and stops propagation so a row wrapping the button doesn't also handle the click. */
import { ChangeDetectionStrategy, Component, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { StarButtonComponent } from './star-button.component';

@Component({
  selector: 'jae-star-button-host',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [StarButtonComponent],
  template: `
    <div role="link" tabindex="0" (click)="onRowClick()" (keydown.enter)="onRowClick()">
      <button jae-star-button title="Toggle favorite" [filled]="filled()" company="NVIDIA" (toggled)="onToggle()"></button>
    </div>
  `,
})
class HostComponent {
  readonly filled = signal(false);
  toggled = 0;
  rowClicks = 0;
  onToggle(): void {
    this.toggled++;
  }
  onRowClick(): void {
    this.rowClicks++;
  }
}

describe('StarButtonComponent', () => {
  it('shows "Favorite {company}" when not filled, and "Unfavorite {company}" when filled', () => {
    TestBed.configureTestingModule({ imports: [HostComponent] });
    const fixture = TestBed.createComponent(HostComponent);
    fixture.detectChanges();

    const button = fixture.nativeElement.querySelector('button') as HTMLButtonElement;
    expect(button.getAttribute('aria-label')).toBe('Favorite NVIDIA');
    expect(button.getAttribute('aria-pressed')).toBe('false');

    fixture.componentInstance.filled.set(true);
    fixture.detectChanges();
    expect(button.getAttribute('aria-label')).toBe('Unfavorite NVIDIA');
    expect(button.getAttribute('aria-pressed')).toBe('true');
  });

  it('clicking emits toggled and stops propagation to an enclosing click handler', () => {
    TestBed.configureTestingModule({ imports: [HostComponent] });
    const fixture = TestBed.createComponent(HostComponent);
    fixture.detectChanges();

    const button = fixture.nativeElement.querySelector('button') as HTMLButtonElement;
    button.dispatchEvent(new MouseEvent('click', { bubbles: true }));

    expect(fixture.componentInstance.toggled).toBe(1);
    expect(fixture.componentInstance.rowClicks).toBe(0);
  });

  it('pressing Enter on a focused button stops the keydown from bubbling to an enclosing row', () => {
    // A native <button>'s Enter keypress also synthesizes a click (handled, with
    // stopPropagation, by onClick above) -- but the keydown itself bubbles first and
    // independently, so without its own stopPropagation the row's (keydown.enter) handler
    // (e.g. row navigation) would still fire.
    TestBed.configureTestingModule({ imports: [HostComponent] });
    const fixture = TestBed.createComponent(HostComponent);
    fixture.detectChanges();

    const button = fixture.nativeElement.querySelector('button') as HTMLButtonElement;
    button.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));

    expect(fixture.componentInstance.rowClicks).toBe(0);
  });
});
