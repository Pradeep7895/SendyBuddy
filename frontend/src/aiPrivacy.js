export function consentToExternalAI(status, purpose, confirm) {
  if (!status?.external_ai_origin) return false;
  const fields = purpose === 'compose'
    ? 'the subject, recipient, context notes and requested length'
    : 'the email subject, sender, up to 3,000 body characters, and extracted tasks, meeting details and clarification questions';
  return confirm(`Allow sending ${fields} to ${status.external_ai_origin} for this request?\n\nThe provider processes this data under its own retention and data-use terms. Attachments are not included.\n\nChoose OK to allow external AI, or Cancel to use local rules and templates.`) === true;
}
