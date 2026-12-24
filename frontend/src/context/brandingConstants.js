import { createContext } from 'react';

export const DEFAULT_BRANDING = {
  institution_name: '',
  display_name: '',
  portal_title: 'Online Examination System',
  short_name: 'EXAM',
  logo_url: '',
  favicon_url: '',
  theme_colors: {},
  login_bg_mode: 'default',
  login_bg_url: '',
  login_bg_color: '',
  status: 'ACTIVE',
  turnstile_enabled: false,
  turnstile_site_key: '',
};

export const BrandingContext = createContext({
  branding: DEFAULT_BRANDING,
  reloadBranding: async () => {},
  setBrandingState: () => {},
});
