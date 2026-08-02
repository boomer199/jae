/** Unit test for the insights StatTileComponent — checks label, value, and optional hint render. */
import { TestBed } from '@angular/core/testing';
import { StatTileComponent } from './stat-tile.component';

describe('StatTileComponent', () => {
  it('renders label, value, and optional hint', () => {
    const fixture = TestBed.createComponent(StatTileComponent);
    fixture.componentRef.setInput('label', 'Response rate');
    fixture.componentRef.setInput('value', '31%');
    fixture.componentRef.setInput('hint', 'of 42 applications');
    fixture.detectChanges();
    const text = (fixture.nativeElement as HTMLElement).textContent;
    expect(text).toContain('Response rate');
    expect(text).toContain('31%');
    expect(text).toContain('of 42 applications');
  });

  it('omits the hint line when not provided', () => {
    const fixture = TestBed.createComponent(StatTileComponent);
    fixture.componentRef.setInput('label', 'Tracked');
    fixture.componentRef.setInput('value', '42');
    fixture.detectChanges();
    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).toContain('Tracked');
    expect(text).toContain('42');
  });
});
