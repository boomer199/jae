/** Unit tests for EmailsComponent — the email inbox triage list: loads on init, renders the
 * classification badge + matched-application link + auto-applied indicator, the status filter
 * (defaults to "new", refetches on tab change, "Urgent" narrows classified to proposed-action
 * emails), and the per-email Apply/Dismiss/Undo actions against EmailsService.updateEmail. */
import { vi } from 'vitest';
import { of } from 'rxjs';
import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';
import { EmailsComponent } from './emails.component';
import { EmailsService } from '../../api/services/emails.service';
import { EmailsUnreadStore } from '../emails-unread.store';

const EMAIL_CLASSIFIED = {
  id: 1,
  from_addr: 'recruiter@nvidia.com',
  subject: 'Update on your application',
  received_at: '2026-07-20T10:00:00Z',
  status: 'classified',
  classification: {
    type: 'interview_invite',
    importance: 'high',
    confidence: 0.92,
    summary: 'They want to schedule a call.',
  },
  matched_application_id: 42,
  matched_application: { company: 'NVIDIA', title: 'SWE Intern' },
  proposed_action: { kind: 'move_stage', target_stage_id: 3 },
  auto_applied: false,
};

const EMAIL_AUTO_APPLIED = {
  id: 2,
  from_addr: 'jobs@acme.com',
  subject: 'Regarding your application',
  received_at: '2026-07-19T09:00:00Z',
  status: 'actioned',
  classification: {
    type: 'rejection',
    importance: 'medium',
    confidence: 0.95,
    summary: 'Not moving forward at this time.',
  },
  matched_application_id: 7,
  matched_application: { company: 'Acme', title: 'Backend Eng' },
  proposed_action: null,
  auto_applied: true,
};

function setup() {
  TestBed.configureTestingModule({
    providers: [provideRouter([{ path: '**', children: [] }]), provideHttpClient(), provideHttpClientTesting()],
  });
  const fixture = TestBed.createComponent(EmailsComponent);
  const http = TestBed.inject(HttpTestingController);
  fixture.detectChanges();
  return { fixture, http };
}

function flushEmails(http: HttpTestingController, emails: unknown[] = [EMAIL_CLASSIFIED, EMAIL_AUTO_APPLIED]) {
  http.expectOne((r) => r.url.endsWith('/api/emails') && r.method === 'GET').flush(emails);
}

function findButton(el: HTMLElement, text: string): HTMLButtonElement {
  const button = Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.trim() === text);
  if (!button) throw new Error(`no button found with text "${text}"`);
  return button as HTMLButtonElement;
}

/** Scopes a button lookup to the smallest ancestor row containing `text` (mirrors the
 * notifications-section spec helper), since Dismiss appears on every row. */
function rowContaining(el: HTMLElement, text: string): HTMLElement {
  const divs = Array.from(el.querySelectorAll('div')) as HTMLElement[];
  const matches = divs.filter((d) => d.textContent?.includes(text) && d.querySelector('button'));
  if (matches.length === 0) throw new Error(`no row with a button found containing "${text}"`);
  return matches.reduce((smallest, d) => (d.textContent!.length < smallest.textContent!.length ? d : smallest));
}

describe('EmailsComponent', () => {
  it('renders the loaded emails: from/subject/received, classification badge, matched-application link, auto-applied indicator', async () => {
    const { fixture, http } = setup();
    flushEmails(http);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('Update on your application');
    expect(el.textContent).toContain('recruiter@nvidia.com');
    expect(el.textContent).toContain('interview_invite');
    expect(el.textContent).toContain('high');
    expect(el.textContent).toContain('They want to schedule a call.');
    const link = el.querySelector('a[href="/applications/42"]');
    expect(link).toBeTruthy();
    expect(link?.textContent).toContain('NVIDIA');

    expect(el.textContent).toContain('Acme');
    expect(el.textContent).toContain('Auto-closed');
  });

  it('shows an empty state when there are no emails', async () => {
    const { fixture, http } = setup();
    flushEmails(http, []);
    await fixture.whenStable();
    fixture.detectChanges();

    expect((fixture.nativeElement as HTMLElement).textContent).toContain('No emails');
  });

  it('defaults the status filter to "new" and switching tabs refetches with the selected status', async () => {
    TestBed.configureTestingModule({
      providers: [provideRouter([{ path: '**', children: [] }]), provideHttpClient(), provideHttpClientTesting()],
    });
    const emailsService = TestBed.inject(EmailsService);
    const listEmailsSpy = vi.spyOn(emailsService, 'listEmails').mockReturnValue(of([]));

    const fixture = TestBed.createComponent(EmailsComponent);
    fixture.detectChanges();
    await fixture.whenStable();

    expect(listEmailsSpy).toHaveBeenCalledWith({ status: 'new' });

    const el = fixture.nativeElement as HTMLElement;
    const dismissedTab = Array.from(el.querySelectorAll('[role="tab"]')).find((b) => b.textContent?.trim() === 'Dismissed');
    expect(dismissedTab).toBeTruthy();
    dismissedTab?.dispatchEvent(new Event('click'));
    fixture.detectChanges();
    await fixture.whenStable();

    expect(listEmailsSpy).toHaveBeenLastCalledWith({ status: 'dismissed' });
  });

  it('Urgent filter loads classified and shows only proposed-action emails', async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([{ path: '**', children: [] }]),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: EmailsUnreadStore, useValue: { count: signal(0), urgent: signal(0), refresh: () => undefined } },
      ],
    });
    const fixture = TestBed.createComponent(EmailsComponent);
    const http = TestBed.inject(HttpTestingController);
    fixture.detectChanges();
    // Initial load is status=new.
    http.expectOne((r) => r.url.endsWith('/api/emails') && r.urlWithParams.includes('status=new')).flush([]);

    fixture.componentInstance.onStatusChange('urgent');
    const req = http.expectOne((r) => r.url.endsWith('/api/emails') && r.urlWithParams.includes('status=classified'));
    req.flush([
      { id: 1, status: 'classified', proposed_action: { kind: 'move_stage', target_stage_id: 3 }, from_addr: 'a@b.com', subject: 'Urgent one' },
      { id: 2, status: 'classified', proposed_action: null, from_addr: 'a@b.com', subject: 'Not urgent' },
    ]);
    await fixture.whenStable();
    fixture.detectChanges();

    const shown = fixture.componentInstance.displayEmails();
    expect(shown.map((e) => e.id)).toEqual([1]);
  });

  it('Apply is shown when a proposed action exists and calls updateEmail with action "apply"', async () => {
    const { fixture, http } = setup();
    flushEmails(http, [EMAIL_CLASSIFIED]);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    findButton(el, 'Apply').dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/emails/1') && r.method === 'PATCH');
    expect(req.request.body).toEqual({ action: 'apply' });
    req.flush({ ...EMAIL_CLASSIFIED, status: 'actioned', proposed_action: null });

    flushEmails(http, []);
    await fixture.whenStable();
  });

  it('triaging an email (Apply) refreshes the nav badge via EmailsUnreadStore.refresh()', async () => {
    const { fixture, http } = setup();
    flushEmails(http, [EMAIL_CLASSIFIED]);
    await fixture.whenStable();
    fixture.detectChanges();

    const refreshSpy = vi
      .spyOn(TestBed.inject(EmailsUnreadStore), 'refresh')
      .mockImplementation(() => undefined);

    const el = fixture.nativeElement as HTMLElement;
    findButton(el, 'Apply').dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/emails/1') && r.method === 'PATCH');
    req.flush({ ...EMAIL_CLASSIFIED, status: 'actioned', proposed_action: null });

    flushEmails(http, []);
    await fixture.whenStable();

    expect(refreshSpy).toHaveBeenCalledTimes(1);
  });

  it('Dismiss calls updateEmail with action "dismiss"', async () => {
    const { fixture, http } = setup();
    flushEmails(http, [EMAIL_CLASSIFIED]);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    findButton(rowContaining(el, 'Update on your application'), 'Dismiss').dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/emails/1') && r.method === 'PATCH');
    expect(req.request.body).toEqual({ action: 'dismiss' });
    req.flush({ ...EMAIL_CLASSIFIED, status: 'dismissed' });

    flushEmails(http, []);
    await fixture.whenStable();
  });

  it('Undo is only shown for an auto-applied email and calls updateEmail with action "undo"', async () => {
    const { fixture, http } = setup();
    flushEmails(http, [EMAIL_CLASSIFIED, EMAIL_AUTO_APPLIED]);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const classifiedButtons = Array.from(rowContaining(el, 'Update on your application').querySelectorAll('button')).map(
      (b) => b.textContent?.trim(),
    );
    expect(classifiedButtons).not.toContain('Undo');
    findButton(rowContaining(el, 'Regarding your application'), 'Undo').dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/emails/2') && r.method === 'PATCH');
    expect(req.request.body).toEqual({ action: 'undo' });
    req.flush({ ...EMAIL_AUTO_APPLIED, auto_applied: false });

    flushEmails(http, []);
    await fixture.whenStable();
  });
});
