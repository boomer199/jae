/** Sidebar navigation data model and content — grouped nav items rendered by ShellComponent. */

export interface NavItem {
  label: string;
  path: string;
}

export interface NavGroup {
  label: string;
  items: NavItem[];
}

/** Sidebar groups per the approved shell design (spec §7). */
export const NAV_GROUPS: NavGroup[] = [
  {
    label: 'Find',
    items: [
      { label: 'Inbox', path: '/inbox' },
      { label: 'Sources', path: '/sources' },
      { label: 'Favorites', path: '/favorites' },
    ],
  },
  {
    label: 'Track',
    items: [
      { label: 'Pipeline', path: '/pipeline' },
      { label: 'Follow-ups', path: '/follow-ups' },
      { label: 'Emails', path: '/emails' },
    ],
  },
  {
    label: 'Prepare',
    items: [
      { label: 'Materials', path: '/materials' },
      { label: 'Network', path: '/network' },
    ],
  },
  {
    label: 'Learn',
    items: [{ label: 'Insights', path: '/insights' }],
  },
];
