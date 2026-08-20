/** Unit test for ShellComponent — asserts all nav groups and the status footer render. */

import { TestBed } from '@angular/core/testing';
import { signal } from '@angular/core';
import { provideRouter } from '@angular/router';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { ShellComponent } from './shell.component';
import { NAV_GROUPS } from './nav';
import { EmailsUnreadStore } from '../pages/emails-unread.store';

describe('ShellComponent', () => {
  it('renders every nav group and the status footer', async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([{ path: '**', children: [] }]),
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    });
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
    TestBed.configureTestingModule({
      providers: [
        provideRouter([{ path: '**', children: [] }]),
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    });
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

  function emailsLink(el: HTMLElement): HTMLAnchorElement {
    const link = Array.from(el.querySelectorAll('a')).find((a) => a.textContent?.includes('Emails'));
    if (!link) throw new Error('no Emails nav link found');
    return link as HTMLAnchorElement;
  }

  it('shows the unread count badge on the Emails nav item when count > 0', async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([{ path: '**', children: [] }]),
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    });
    TestBed.inject(EmailsUnreadStore).count.set(3);

    const fixture = TestBed.createComponent(ShellComponent);
    await fixture.whenStable();
    fixture.detectChanges();

    const link = emailsLink(fixture.nativeElement as HTMLElement);
    expect(link.textContent).toContain('3');
    expect(link.querySelector('.rounded-control.bg-accent')).toBeTruthy();
  });

  it('hides the Emails badge when the count is 0', async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([{ path: '**', children: [] }]),
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    });
    TestBed.inject(EmailsUnreadStore).count.set(0);

    const fixture = TestBed.createComponent(ShellComponent);
    await fixture.whenStable();
    fixture.detectChanges();

    const link = emailsLink(fixture.nativeElement as HTMLElement);
    expect(link.querySelector('.rounded-control.bg-accent')).toBeNull();
  });

  it('shows a warn-colored urgent badge on the Emails nav item when urgent > 0', async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([{ path: '**', children: [] }]),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: EmailsUnreadStore, useValue: { count: signal(5), urgent: signal(2) } },
      ],
    });

    const fixture = TestBed.createComponent(ShellComponent);
    await fixture.whenStable();
    fixture.detectChanges();

    const link = emailsLink(fixture.nativeElement as HTMLElement);
    expect(link.querySelector('.rounded-control.bg-warn')?.textContent).toContain('2');
    // Scoped to the badge container, not the whole shell: the health indicator's status dot
    // is a true circle (rounded-full is allowed there per the design system).
    expect(link.innerHTML).not.toMatch(/rounded-full|999px/);
  });

  it('hides the urgent badge when the urgent count is 0', async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([{ path: '**', children: [] }]),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: EmailsUnreadStore, useValue: { count: signal(5), urgent: signal(0) } },
      ],
    });

    const fixture = TestBed.createComponent(ShellComponent);
    await fixture.whenStable();
    fixture.detectChanges();

    const link = emailsLink(fixture.nativeElement as HTMLElement);
    expect(link.querySelector('.rounded-control.bg-warn')).toBeNull();
    // Scoped to the badge container, not the whole shell: the health indicator's status dot
    // is a true circle (rounded-full is allowed there per the design system).
    expect(link.innerHTML).not.toMatch(/rounded-full|999px/);
  });
});
