/** The people behind Sir Jee — shown on the landing page and on the usage-limit screen. */
export const FOUNDERS = [
  { initials: 'MH', name: 'Mufeez Hanif', role: 'Founder' },
  { initials: 'AA', name: 'Abdul Rahman Azam', role: 'Co-founder' },
] as const;

/** WhatsApp contact for access requests, as printed locally and as wa.me needs it. */
export const WHATSAPP_DISPLAY = '0316 3677527';
export const WHATSAPP_INTERNATIONAL = '923163677527';

export function whatsappLink(message: string): string {
  return `https://wa.me/${WHATSAPP_INTERNATIONAL}?text=${encodeURIComponent(message)}`;
}
