/** Unit test for TourComponent — shows on first visit, hides and persists a flag once dismissed. */
import { TestBed } from '@angular/core/testing';
import { TourComponent } from './tour.component';

describe('TourComponent', () => {
  beforeEach(() => localStorage.removeItem('jae_tour_seen'));

  it('renders the intro on first visit and hides after dismiss', async () => {
    TestBed.configureTestingModule({ providers: [] });
    const fixture = TestBed.createComponent(TourComponent);
    fixture.detectChanges();
    await fixture.whenStable();
    expect((fixture.nativeElement as HTMLElement).textContent).toContain("Here's how JAE works");

    fixture.componentInstance.dismiss();
    fixture.detectChanges();
    expect(fixture.componentInstance.visible()).toBe(false);
    expect(localStorage.getItem('jae_tour_seen')).toBe('1');
  });

  it('stays hidden when the flag is already set', () => {
    localStorage.setItem('jae_tour_seen', '1');
    TestBed.configureTestingModule({ providers: [] });
    const fixture = TestBed.createComponent(TourComponent);
    fixture.detectChanges();
    expect(fixture.componentInstance.visible()).toBe(false);
    expect((fixture.nativeElement as HTMLElement).textContent).not.toContain("Here's how JAE works");
  });
});
