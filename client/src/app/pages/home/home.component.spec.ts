/** Unit test — HomeComponent renders the marketing hero, both CTAs (register + login), and the
 * feature grid describing what JAE does. */
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { HomeComponent } from './home.component';

describe('HomeComponent', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideRouter([{ path: '**', children: [] }])],
    });
  });

  it('renders a hero and both call-to-action links', async () => {
    const fixture = TestBed.createComponent(HomeComponent);
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;

    expect(el.querySelector('h1')?.textContent).toContain('job search');

    const hrefs = Array.from(el.querySelectorAll('a')).map((a) => a.getAttribute('href'));
    expect(hrefs).toContain('/register');
    expect(hrefs).toContain('/login');
  });

  it('describes JAE features truthfully (free + optional AI scoring)', async () => {
    const fixture = TestBed.createComponent(HomeComponent);
    await fixture.whenStable();
    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';

    expect(text).toContain('What JAE does');
    expect(text).toContain('deterministic');
    expect(text).toContain('cost-gated');
    expect(text).toContain('own words');
  });
});
