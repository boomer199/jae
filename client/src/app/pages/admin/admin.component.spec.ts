/** Unit tests for AdminComponent — renders stat tiles + the user/source/suggestion tables from a
 * mocked payload, and verifies the toggle-admin, disable-user, source-toggle, and approve actions
 * call the matching admin/source-suggestion service methods. */
import { vi } from 'vitest';
import { of } from 'rxjs';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { AdminComponent } from './admin.component';
import { AdminService } from '../../api/services/admin.service';
import { SourceSuggestionsService } from '../../api/services/source-suggestions.service';
import { AdminStats } from '../../api/models/admin-stats';
import { AdminUser } from '../../api/models/admin-user';
import { AdminSource } from '../../api/models/admin-source';
import { SourceSuggestion } from '../../api/models/source-suggestion';

const STATS: AdminStats = {
  total_users: 3,
  active_users: 2,
  admin_users: 1,
  total_jobs: 10,
  active_sources: 4,
  total_applications: 7,
  total_notifications: 5,
  total_ai_spend_usd: 1.5,
  last_import_run: { started_at: '2026-08-19T00:00:00+00:00', status: 'ok' },
};

const USERS: AdminUser[] = [
  {
    id: 1,
    email: 'owner@example.com',
    display_name: 'Owner',
    is_admin: true,
    is_active: true,
    application_count: 4,
    overlay_count: 2,
    ai_spend_usd: 1.5,
    created_at: '2026-01-01T00:00:00+00:00',
  },
  {
    id: 2,
    email: 'user@example.com',
    display_name: 'User',
    is_admin: false,
    is_active: true,
    application_count: 0,
    overlay_count: 0,
    ai_spend_usd: 0,
    created_at: '2026-02-01T00:00:00+00:00',
  },
];

const SOURCES: AdminSource[] = [
  { id: 9, key: 'acme', source_type: 'greenhouse', is_active: true, last_status: 'ok' },
];

const PENDING: SourceSuggestion[] = [
  { id: 5, company_name: 'NewCo', careers_url: 'https://newco.com/careers', status: 'pending' },
];

function setup() {
  TestBed.configureTestingModule({
    providers: [provideHttpClient(), provideHttpClientTesting()],
  });
  const admin = TestBed.inject(AdminService);
  const suggestions = TestBed.inject(SourceSuggestionsService);
  vi.spyOn(admin, 'adminGetStats').mockReturnValue(of(STATS));
  vi.spyOn(admin, 'adminListUsers').mockReturnValue(of(USERS));
  vi.spyOn(admin, 'adminListSources').mockReturnValue(of(SOURCES));
  vi.spyOn(suggestions, 'listPendingSourceSuggestions').mockReturnValue(of(PENDING));
  const fixture = TestBed.createComponent(AdminComponent);
  fixture.detectChanges();
  return { fixture, admin, suggestions };
}

describe('AdminComponent', () => {
  it('renders stat tiles and the user/source/suggestion rows', async () => {
    const { fixture } = setup();
    await fixture.whenStable();
    fixture.detectChanges();
    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).toContain('Users');
    expect(text).toContain('AI spend');
    expect(text).toContain('owner@example.com');
    expect(text).toContain('user@example.com');
    expect(text).toContain('acme');
    expect(text).toContain('NewCo');
  });

  it('toggles a user admin flag through the service', async () => {
    const { fixture, admin } = setup();
    await fixture.whenStable();
    const spy = vi
      .spyOn(admin, 'adminSetUserAdmin')
      .mockReturnValue(of({ ...USERS[1], is_admin: true }));
    fixture.componentInstance.toggleAdmin(USERS[1]);
    expect(spy).toHaveBeenCalledWith({ user_id: 2, body: { is_admin: true } });
  });

  it('disables a user through the service', async () => {
    const { fixture, admin } = setup();
    await fixture.whenStable();
    const spy = vi
      .spyOn(admin, 'adminSetUserActive')
      .mockReturnValue(of({ ...USERS[1], is_active: false }));
    fixture.componentInstance.toggleActive(USERS[1]);
    expect(spy).toHaveBeenCalledWith({ user_id: 2, body: { is_active: false } });
  });

  it('toggles a source through the service', async () => {
    const { fixture, admin } = setup();
    await fixture.whenStable();
    const spy = vi
      .spyOn(admin, 'adminSetSourceActive')
      .mockReturnValue(of({ ...SOURCES[0], is_active: false }));
    fixture.componentInstance.toggleSource(SOURCES[0]);
    expect(spy).toHaveBeenCalledWith({ source_id: 9, body: { is_active: false } });
  });

  it('approves a pending request with the admin-supplied source mapping and drops it', async () => {
    const { fixture, suggestions } = setup();
    await fixture.whenStable();
    const spy = vi
      .spyOn(suggestions, 'approveSourceSuggestion')
      .mockReturnValue(of({ ...PENDING[0], status: 'approved' }));
    // No mapping yet -> approve is a no-op.
    fixture.componentInstance.approve(PENDING[0]);
    expect(spy).not.toHaveBeenCalled();

    fixture.componentInstance.setMapType(5, 'greenhouse');
    fixture.componentInstance.setMapKey(5, 'newco');
    fixture.componentInstance.approve(PENDING[0]);
    expect(spy).toHaveBeenCalledWith({
      suggestion_id: 5,
      body: { source_type: 'greenhouse', key: 'newco', label: undefined },
    });
    expect(fixture.componentInstance.pending().length).toBe(0);
  });
});
