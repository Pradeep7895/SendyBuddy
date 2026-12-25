const controls = /[\u0000-\u001f\u007f\u202a-\u202e\u2066-\u2069]/u;

export function secureUrl(value) {
  if (typeof value !== 'string' || value.length > 4096 || controls.test(value)
      || !/^https:\/\/[^/\\\s]/i.test(value) || value.includes('\\')) return null;
  try {
    const url = new URL(value);
    if (url.username || url.port) return null;
    if (url.password) return null;
    return url;
  } catch {
    return null;
  }
}

export function calendarLink(value) {
  const url = secureUrl(value);
  return url?.hostname === 'calendar.google.com' && url.pathname.startsWith('/calendar/')
    ? url.href : null;
}

export function authorizeGoogle(value) {
  const url = secureUrl(value);
  if (url?.hostname !== 'accounts.google.com' || !/^\/o\/oauth2\/(v2\/)?auth$/.test(url.pathname)) {
    throw new Error('Unexpected Google sign-in destination.');
  }
  window.location.assign(url.href);
}

export function fileRisk(name) {
  return controls.test(name) || /\.(exe|bat|cmd|msi|ps1|vbs|scr|js|jar|lnk|hta|iso|zip|rar|7z|html?|svg|docm|xlsm|pptm)(?:[. ]*)$/i.test(name);
}

// Public warning vocabulary. These patterns match words in a message locally.
const warningPatterns = [
  /\bpassword\b/i,
  /\bpasscode\b/i,
  /\botp\b/i,
  /\bone[ _-]time code\b/i,
  /\bapi[ _-]?key\b/i,
  /\bprivate key\b/i,
  /\bsecret\b/i,
  /\bconfidential\b/i,
  /\baccess[ _-]?token\b/i,
  /\b(?:\d[ -]?){13,19}\b/,
];

export function sensitive(text) {
  return warningPatterns.some(pattern => pattern.test(text));
}

export function otherRecipients(values, self) {
  return [...new Set(values.flatMap(value => (value || '').split(/[;,]/))
    .map(value => value.trim().toLowerCase()).filter(value => value && value !== self?.toLowerCase()))];
}
