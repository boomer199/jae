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
});
