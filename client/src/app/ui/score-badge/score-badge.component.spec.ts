/** Unit tests for ScoreBadgeComponent — verifies the color band by score and the unscored dash. */
import { TestBed } from '@angular/core/testing';
import { ScoreBadgeComponent } from './score-badge.component';

function render(score: number | null | undefined) {
  const fixture = TestBed.createComponent(ScoreBadgeComponent);
  fixture.componentRef.setInput('score', score);
  fixture.detectChanges();
  return fixture;
}

describe('ScoreBadgeComponent', () => {
  it('renders a dash and the neutral band when unscored', () => {
    const fixture = render(null);
    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent?.trim()).toBe('—');
    expect(el.className).toContain('text-muted');
  });

  it('bands a high score as ok', () => {
    const fixture = render(90);
    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent?.trim()).toBe('90');
    expect(el.className).toContain('text-ok');
  });

  it('bands a mid score as accent', () => {
    const fixture = render(60);
    expect((fixture.nativeElement as HTMLElement).className).toContain('text-accent-text');
  });

  it('bands a low score as danger', () => {
    const fixture = render(10);
    expect((fixture.nativeElement as HTMLElement).className).toContain('text-danger');
  });

  it('never uses a pill shape', () => {
    const fixture = render(42);
    expect((fixture.nativeElement as HTMLElement).className).not.toMatch(/rounded-full|999px/);
  });
});
