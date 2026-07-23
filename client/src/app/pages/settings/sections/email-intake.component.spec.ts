/** Unit tests for EmailIntakeSectionComponent — loads the inbound address/token + toggles on
 * init, Copy writes the address to the clipboard, Regenerate calls updateEmailSettings with
 * regenerate_token:true, and toggling auto-reject + Save calls updateEmailSettings with the
 * edited enabled/auto_reject_enabled/reject_confidence body. */
import { vi } from 'vitest';
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { EmailIntakeSectionComponent } from './email-intake.component';

const SETTINGS = {
  enabled: false,
  auto_reject_enabled: false,
  inbound_address: 'inbox+abc123@mail.jae.app',
  inbound_token: 'abc123',
  reject_confidence: 0.9,
};

function setup(settings: Record<string, unknown> = SETTINGS) {
  TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
  const fixture = TestBed.createComponent(EmailIntakeSectionComponent);
  const http = TestBed.inject(HttpTestingController);
  fixture.detectChanges();
  http.expectOne((r) => r.url.endsWith('/api/email/settings') && r.method === 'GET').flush(settings);
  return { fixture, http };
}

function findButton(el: HTMLElement, text: string): HTMLButtonElement {
  const button = Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.trim() === text);
  if (!button) throw new Error(`no button found with text "${text}"`);
  return button as HTMLButtonElement;
}

describe('EmailIntakeSectionComponent', () => {
  it('loads and renders the inbound address, the enabled/auto-reject toggles, and a clear auto-reject warning', async () => {
    const { fixture } = setup();
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('inbox+abc123@mail.jae.app');
    expect(el.querySelector('input[aria-label="Enabled"]')).toBeTruthy();
    expect(el.querySelector('input[aria-label="Auto-reject confident rejections"]')).toBeTruthy();
    expect(el.textContent?.toLowerCase()).toContain('auto-closes an application');
    expect(el.textContent?.toLowerCase()).toContain('reversible');
    expect(el.textContent?.toLowerCase()).toContain("you'll be notified");
  });

  it('Copy writes the inbound address to the clipboard', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { clipboard: { writeText } });

    const { fixture } = setup();
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    findButton(el, 'Copy').dispatchEvent(new Event('click'));

    expect(writeText).toHaveBeenCalledWith('inbox+abc123@mail.jae.app');
  });

  it('Regenerate calls updateEmailSettings with regenerate_token:true and shows the new address', async () => {
    const { fixture, http } = setup();
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    findButton(el, 'Regenerate').dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/email/settings') && r.method === 'PUT');
    expect(req.request.body).toEqual({ regenerate_token: true });
    req.flush({ ...SETTINGS, inbound_address: 'inbox+newtoken@mail.jae.app', inbound_token: 'newtoken' });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).toContain('inbox+newtoken@mail.jae.app');
  });

  it('toggling auto-reject and clicking Save calls updateEmailSettings with the edited fields', async () => {
    const { fixture, http } = setup();
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const autoRejectToggle = el.querySelector('input[aria-label="Auto-reject confident rejections"]') as HTMLInputElement;
    autoRejectToggle.checked = true;
    autoRejectToggle.dispatchEvent(new Event('change'));
    fixture.detectChanges();

    findButton(el, 'Save').dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/email/settings') && r.method === 'PUT');
    expect(req.request.body).toEqual({ enabled: false, auto_reject_enabled: true, reject_confidence: 0.9 });
    req.flush({ ...SETTINGS, auto_reject_enabled: true });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).toContain('Saved.');
  });
});
