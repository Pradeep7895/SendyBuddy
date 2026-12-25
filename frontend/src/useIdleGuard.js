import { useEffect, useState } from 'react';
import { recordActivity, logoutUser } from './services/api';

export function useIdleGuard(profile) {
  const [warning, setWarning] = useState('');
  useEffect(() => {
    setWarning('');
    if (!profile) return;
    const minute = 60000;
    const expires = Date.now() + profile.session_expires_in * 1000;
    const key = 'sendybuddy:activity:' + profile.session_marker;
    let last = Date.now();
    let reported = 0;
    let stopped = false;

    function check() {
      const now = Date.now();
      if (stopped) return;
      if (now >= expires || now - last >= 15 * minute) {
        stopped = true;
        // Start revocation with the current CSRF token, then remove private UI immediately.
        if (now < expires) logoutUser().catch(() => {});
        window.dispatchEvent(new Event('sendybuddy:session-expired'));
        return;
      }
      setWarning(expires - now <= minute ? 'Session expires in under a minute. Save your work now.'
        : now - last >= 14 * minute ? 'Signing out in under a minute. Interact to stay signed in.' : '');
    }

    function activity(event) {
      check();
      if (stopped || !event.isTrusted) return;
      last = Date.now();
      check();
      if (last - reported < 30000) return;
      reported = last;
      recordActivity().then(() => {
        if (!stopped) {
          try { localStorage.setItem(key, String(reported)); } catch { /* storage disabled */ }
        }
      }).catch(() => { reported = 0; });
    }
    function shared(event) {
      const timestamp = Number(event.newValue);
      if (event.key === key && timestamp > last && timestamp <= Date.now()) last = timestamp;
    }
    const inputs = ['keydown', 'pointerdown', 'wheel', 'touchstart'];
    inputs.forEach(name => window.addEventListener(name, activity, true));
    window.addEventListener('storage', shared);
    document.addEventListener('visibilitychange', check);
    const timer = setInterval(check, 1000);
    check();
    return () => {
      stopped = true;
      clearInterval(timer);
      inputs.forEach(name => window.removeEventListener(name, activity, true));
      window.removeEventListener('storage', shared);
      document.removeEventListener('visibilitychange', check);
    };
  }, [profile]);
  return warning;
}
