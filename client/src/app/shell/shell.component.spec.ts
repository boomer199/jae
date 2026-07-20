/** Unit test for ShellComponent — asserts all nav groups and the status footer render. */

import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { ShellComponent } from './shell.component';
import { NAV_GROUPS } from './nav';

describe('ShellComponent', () => {
  it('renders every nav group and the status footer', async () => {
    TestBed.configureTestingModule({ providers: [provideRouter([{ path: '**', children: [] }])] });
    const fixture = TestBed.createComponent(ShellComponent);
    await fixture.whenStable();
    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    for (const group of NAV_GROUPS) {
      expect(text).toContain(group.label);
      for (const item of group.items) expect(text).toContain(item.label);
    }
    expect(text).toContain('AI spend');
    expect(text).toContain('Settings');
  });

  it('keeps the nav rail full-height and fixed while only <main> scrolls', async () => {
    TestBed.configureTestingModule({ providers: [provideRouter([{ path: '**', children: [] }])] });
    const fixture = TestBed.createComponent(ShellComponent);
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;

    const nav = el.querySelector('nav') as HTMLElement;
    expect(nav.classList).toContain('sticky');
    expect(nav.classList).toContain('h-dvh');
    expect(nav.classList).toContain('overflow-y-auto');

    const main = el.querySelector('main') as HTMLElement;
    expect(main.classList).toContain('overflow-y-auto');

    // The page itself must not be the scroll container -- only main scrolls.
    expect(el.querySelector(':scope > div')?.classList).not.toContain('min-h-dvh');
  });
});
