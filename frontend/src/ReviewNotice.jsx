import React from 'react';
import { fileRisk, otherRecipients, sensitive } from './security.js';

export const AccountEmail = React.createContext('');

export default function ReviewNotice({ recipients, files = [], text, invitation = false }) {
  const self = React.useContext(AccountEmail);
  const others = otherRecipients(recipients, self);
  const ownDomain = self?.toLowerCase().split('@').pop();
  const external = others.some(address => address.split('@').pop() !== ownDomain);
  const risky = files.some(file => fileRisk(file.name || file));
  const privateData = sensitive(text);
  if (!others.length && !risky && !privateData) return null;
  return (
    <aside className="security-note" role="note">
      {others.length > 0 && <p><strong>{invitation ? 'Guests to verify' : 'Recipients besides you'}</strong>
        {' '}{others.map(address => <bdi className="recipient-review" key={address}>{address}</bdi>)}</p>}
      {external && <p>At least one address is outside your email domain. Verify the destination before continuing.</p>}
      {privateData && <p>Possible sensitive information. Check for credentials, codes and private numbers before sharing.</p>}
      {risky && <p>Check the file extension. Executables, archives and active documents can contain harmful content.</p>}
    </aside>
  );
}
