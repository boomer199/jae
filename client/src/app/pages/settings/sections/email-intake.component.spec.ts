/** Unit tests for EmailIntakeSectionComponent — loads the inbound address/token + toggles +
 * mailbox status on init, Copy/Regenerate/Save behave as before, and the new "Connect your job
 * mailbox" card: the Advanced host/port/folder fold, the connected-password indicator, Connect
 * mailbox, Test connection (ok/fail), last-sync status, and Sync now. */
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
  imap_host: 'imap.gmail.com',
  imap_port: 993,
  imap_username: null,
  imap_folder: 'INBOX',
  imap_password_set: false,
  imap_last_poll_at: null,
  imap_last_status: null,
  imap_last_error: null,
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

function fieldByLabel(root: HTMLElement, label: string): HTMLInputElement {
  const span = Array.from(root.querySelectorAll('label > span')).find((s) => s.textContent?.trim() === label);
  const el = span?.parentElement?.querySelector('input, textarea, select');
  if (!el) throw new Error(`No field found for label "${label}"`);
  return el as HTMLInputElement;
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

  it('renders the mailbox card with Gmail app-password guidance and a collapsed Advanced fold', async () => {
    const { fixture } = setup();
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('Connect your job mailbox');
    expect(el.textContent?.toLowerCase()).toContain('app password');
    expect(el.textContent?.toLowerCase()).toContain('2-step verification');
    expect(() => fieldByLabel(el, 'IMAP host')).toThrow();
  });

  it('Advanced reveals Gmail-prefilled host/port/folder fields', async () => {
    const { fixture } = setup();
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    findButton(el, 'Advanced').dispatchEvent(new Event('click'));
    fixture.detectChanges();

    expect(fieldByLabel(el, 'IMAP host').value).toBe('imap.gmail.com');
    expect(fieldByLabel(el, 'IMAP port').value).toBe('993');
    expect(fieldByLabel(el, 'IMAP folder').value).toBe('INBOX');
  });

  it('shows a connected indicator instead of the password value when imap_password_set is true', async () => {
    const { fixture } = setup({ ...SETTINGS, imap_username: 'me@gmail.com', imap_password_set: true });
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const passwordField = fieldByLabel(el, 'App password');
    expect(passwordField.value).toBe('');
    expect(passwordField.getAttribute('type')).toBe('password');
    expect(el.textContent?.toLowerCase()).toContain('connected');
  });

  it('does not claim "connected" when no password has been set yet', async () => {
    const { fixture } = setup();
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent?.toLowerCase()).not.toContain('connected');
  });

  it('Connect mailbox saves the mailbox address/password/advanced fields via updateEmailSettings', async () => {
    const { fixture, http } = setup();
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const usernameField = fieldByLabel(el, 'Mailbox address');
    usernameField.value = 'me@gmail.com';
    usernameField.dispatchEvent(new Event('input'));

    const passwordField = fieldByLabel(el, 'App password');
    passwordField.value = 'abcd efgh ijkl mnop';
    passwordField.dispatchEvent(new Event('input'));
    fixture.detectChanges();

    findButton(el, 'Connect mailbox').dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/email/settings') && r.method === 'PUT');
    expect(req.request.body).toEqual({
      imap_username: 'me@gmail.com',
      imap_host: 'imap.gmail.com',
      imap_port: 993,
      imap_folder: 'INBOX',
      imap_password: 'abcd efgh ijkl mnop',
    });
    req.flush({ ...SETTINGS, imap_username: 'me@gmail.com', imap_password_set: true });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).toContain('me@gmail.com');
    expect(el.textContent?.toLowerCase()).toContain('connected');
  });

  it('Connect mailbox omits imap_password when the field is left blank (does not clear a stored password)', async () => {
    const { fixture, http } = setup({ ...SETTINGS, imap_username: 'me@gmail.com', imap_password_set: true });
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    findButton(el, 'Advanced').dispatchEvent(new Event('click'));
    fixture.detectChanges();
    const folderField = fieldByLabel(el, 'IMAP folder');
    folderField.value = 'Jobs';
    folderField.dispatchEvent(new Event('input'));
    fixture.detectChanges();

    findButton(el, 'Connect mailbox').dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/email/settings') && r.method === 'PUT');
    expect(req.request.body).toEqual({
      imap_username: 'me@gmail.com',
      imap_host: 'imap.gmail.com',
      imap_port: 993,
      imap_folder: 'Jobs',
    });
    req.flush({ ...SETTINGS, imap_username: 'me@gmail.com', imap_password_set: true, imap_folder: 'Jobs' });
  });

  it('Test connection is disabled until a mailbox password is saved (Connect first, then Test)', async () => {
    const { fixture } = setup({ ...SETTINGS, imap_username: 'me@gmail.com' });
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(findButton(el, 'Test connection').disabled).toBe(true);

    const passwordField = fieldByLabel(el, 'App password');
    passwordField.value = 'abcd efgh ijkl mnop';
    passwordField.dispatchEvent(new Event('input'));
    fixture.detectChanges();

    // Typing a password locally (not yet saved) must not enable Test -- it posts no body and
    // tests the STORED row, so it stays gated on imapPasswordSet() until Connect mailbox runs.
    expect(findButton(el, 'Test connection').disabled).toBe(true);
  });

  it('Test connection is enabled once a mailbox password is saved', async () => {
    const { fixture } = setup({ ...SETTINGS, imap_username: 'me@gmail.com', imap_password_set: true });
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(findButton(el, 'Test connection').disabled).toBe(false);
  });

  it('Test connection shows an ok result', async () => {
    const { fixture, http } = setup({ ...SETTINGS, imap_username: 'me@gmail.com', imap_password_set: true });
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    findButton(el, 'Test connection').dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/email/settings/test') && r.method === 'POST');
    req.flush({ ok: true, error: null });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).toContain('Connection ok.');
  });

  it('Test connection shows a failure result with the error message', async () => {
    const { fixture, http } = setup({ ...SETTINGS, imap_username: 'me@gmail.com', imap_password_set: true });
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    findButton(el, 'Test connection').dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/email/settings/test') && r.method === 'POST');
    req.flush({ ok: false, error: 'Login failed' });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).toContain('Login failed');
  });

  it('shows "Never run yet." when the mailbox has never synced', async () => {
    const { fixture } = setup();
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('Never run yet.');
  });

  it('shows the last-sync status and a relative time when the mailbox has synced', async () => {
    const pollAt = new Date(Date.now() - 15 * 60 * 1000).toISOString();
    const { fixture } = setup({
      ...SETTINGS,
      imap_username: 'me@gmail.com',
      imap_password_set: true,
      imap_last_status: 'ok',
      imap_last_poll_at: pollAt,
    });
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('ok');
    expect(el.textContent).toContain('15 min ago');
  });

  it('Sync now calls sync, refreshes settings, and shows the ingested count', async () => {
    const { fixture, http } = setup({ ...SETTINGS, imap_username: 'me@gmail.com', imap_password_set: true });
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    findButton(el, 'Sync now').dispatchEvent(new Event('click'));

    const syncReq = http.expectOne((r) => r.url.endsWith('/api/email/settings/sync') && r.method === 'POST');
    syncReq.flush({ ingested: 3 });

    const getReq = http.expectOne((r) => r.url.endsWith('/api/email/settings') && r.method === 'GET');
    getReq.flush({ ...SETTINGS, imap_username: 'me@gmail.com', imap_password_set: true, imap_last_status: 'ok' });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).toContain('Synced 3 messages.');
  });
});
