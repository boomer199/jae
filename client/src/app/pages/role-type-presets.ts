/** Shared one-tap role-type presets, spanning industries (not just tech) — used by the onboarding
 * wizard and the Settings → Role types page so both offer the same quick-add options. A role type
 * is a job the user targets; it drives discovery + the role_match scoring dimension. */
export interface RoleTypePreset {
  key: string;
  label: string;
}

export const ROLE_TYPE_PRESETS: RoleTypePreset[] = [
  { key: 'software_engineer', label: 'Software Engineer' },
  { key: 'data_scientist', label: 'Data Scientist / Analyst' },
  { key: 'product_manager', label: 'Product Manager' },
  { key: 'ux_designer', label: 'UX / Product Designer' },
  { key: 'investment_banking', label: 'Investment Banking' },
  { key: 'financial_analyst', label: 'Financial Analyst' },
  { key: 'accounting', label: 'Accounting' },
  { key: 'management_consulting', label: 'Management Consulting' },
  { key: 'marketing', label: 'Marketing' },
  { key: 'sales', label: 'Sales' },
  { key: 'operations', label: 'Operations' },
  { key: 'human_resources', label: 'Human Resources' },
];
