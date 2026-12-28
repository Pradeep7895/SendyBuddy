export const canDeleteLocal = email => email?.can_delete_local === true;

export function confirmedIds(result) {
  return new Set((result?.outcomes || []).filter(row => row.status === 'confirmed').map(row => row.email_id));
}

export function summarizeOutcomes(result) {
  const outcomes = result?.outcomes || [];
  return {
    confirmed: outcomes.filter(row => row.status === 'confirmed').length,
    unresolved: outcomes.filter(row => row.status !== 'confirmed').length,
    retryIds: outcomes.filter(row => row.status !== 'confirmed' && row.retryable === true).map(row => row.email_id),
    folders: [...new Set(outcomes.filter(row => row.status === 'confirmed').flatMap(row => row.folders || []))]
  };
}
