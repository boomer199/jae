/** Unit test for SettingsComponent — verifies the section rail renders all labels. */
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { SettingsComponent } from './settings.component';

describe('SettingsComponent', () => {
  it('renders the section rail', async () => {
    TestBed.configureTestingModule({
      providers: [provideRouter([{ path: '**', children: [] }]), provideHttpClient(), provideHttpClientTesting()],
    });
    const fixture = TestBed.createComponent(SettingsComponent);
    await fixture.whenStable();
    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    for (const label of [
      'Candidate Profile',
      'AI provider',
      'Writing samples',
      'Role types',
      'Stages',
    ]) {
      expect(text).toContain(label);
    }
  });
});
