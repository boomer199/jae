/**
 * Network page — the user's networking contacts: an add-contact form, a status filter + name
 * search, and the contact list (name · company · title · relationship chip · status), each row a
 * link to the contact detail page. Empty state when there are none.
 */
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { ContactsService } from '../api/services/contacts.service';
import { ContactListItem } from '../api/models/contact-list-item';
import { ContactCreate } from '../api/models/contact-create';
import { ButtonComponent } from '../ui/button/button.component';
import { TextFieldComponent } from '../ui/text-field/text-field.component';
import { TagComponent } from '../ui/tag/tag.component';
import { EmptyStateComponent } from '../ui/empty-state/empty-state.component';
import { SkeletonComponent } from '../ui/skeleton/skeleton.component';
import { SelectComponent, SelectOption } from '../ui/select/select.component';

const RELATIONSHIPS = ['recruiter', 'referrer', 'employee', 'friend', 'other'] as const;
const STATUSES = ['to_reach_out', 'reached_out', 'in_conversation', 'referred', 'closed'] as const;

function statusLabel(status: string | undefined): string {
  return (status ?? '').replace(/_/g, ' ') || 'to reach out';
}

const RELATIONSHIP_OPTIONS: SelectOption[] = RELATIONSHIPS.map((r) => ({ value: r, label: r }));
const STATUS_FILTER_OPTIONS: SelectOption[] = [
  { value: '', label: 'All statuses' },
  ...STATUSES.map((s) => ({ value: s, label: statusLabel(s) })),
];

@Component({
  selector: 'jae-network',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    RouterLink,
    ButtonComponent,
    TextFieldComponent,
    TagComponent,
    EmptyStateComponent,
    SkeletonComponent,
    SelectComponent,
  ],
  templateUrl: './network.component.html',
})
export class NetworkComponent {
  private readonly api = inject(ContactsService);

  readonly relationshipOptions = RELATIONSHIP_OPTIONS;
  readonly statusFilterOptions = STATUS_FILTER_OPTIONS;

  readonly contacts = signal<ContactListItem[]>([]);
  readonly loading = signal(true);
  readonly loadError = signal<string | null>(null);

  readonly query = signal('');
  readonly statusFilter = signal('');

  // Add-contact form
  readonly newName = signal('');
  readonly newCompany = signal('');
  readonly newRelationship = signal<string>('other');
  readonly adding = signal(false);

  readonly filtered = computed(() => {
    const q = this.query().trim().toLowerCase();
    const status = this.statusFilter();
    return this.contacts().filter((c) => {
      if (status && c.status !== status) return false;
      if (!q) return true;
      return (c.name ?? '').toLowerCase().includes(q) || (c.company ?? '').toLowerCase().includes(q);
    });
  });

  constructor() {
    this.load();
  }

  statusText(status: string | undefined): string {
    return statusLabel(status);
  }

  private load(): void {
    this.loading.set(true);
    this.api.listContacts({}).subscribe({
      next: (list) => {
        this.contacts.set(list);
        this.loading.set(false);
      },
      error: () => {
        this.loading.set(false);
        this.loadError.set("Couldn't load your contacts.");
      },
    });
  }

  onStatusFilterChange(value: string): void {
    this.statusFilter.set(value);
  }

  onRelationshipChange(value: string): void {
    this.newRelationship.set(value);
  }

  addContact(): void {
    const name = this.newName().trim();
    if (!name) return;
    this.adding.set(true);
    this.api
      .createContact({
        body: {
          name,
          company: this.newCompany().trim(),
          relationship: this.newRelationship() as ContactCreate['relationship'],
        },
      })
      .subscribe({
        next: (created) => {
          this.contacts.update((list) => [created, ...list]);
          this.newName.set('');
          this.newCompany.set('');
          this.newRelationship.set('other');
          this.adding.set(false);
        },
        error: () => this.adding.set(false),
      });
  }
}
