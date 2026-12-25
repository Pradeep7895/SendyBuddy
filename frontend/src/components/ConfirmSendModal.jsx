import ReviewNotice from '../ReviewNotice';
import React from 'react';

/**
 * ConfirmSendModal
 * Explicit confirmation dialog presented to the user before any email is dispatched.
 * Displays To, CC, BCC, Subject, Attachments, and full email body preview.
 */
export default function ConfirmSendModal({
  isOpen,
  onClose,
  onConfirmSend,
  isSending = false,
  error = null,
  emailData = {
    to: '',
    cc: '',
    bcc: '',
    subject: '',
    body: '',
    attachments: []
  }
}) {
  React.useEffect(() => {
    const handleKeyDown = (e) => {
      if (e.key === 'Escape' && isOpen && !isSending) {
        onClose();
      }
    };
    if (isOpen) {
      window.addEventListener('keydown', handleKeyDown);
    }
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, isSending, onClose]);

  if (!isOpen) return null;

  const { to, cc, bcc, subject, body, attachments = [] } = emailData;

  return (
    <div className="modal-overlay" onClick={() => !isSending && onClose()}>
      <div
        className="modal-content confirm-modal-content"
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
      >
        <div className="modal-header confirm-modal-header">
          <div className="confirm-title-group">
            <span className="confirm-badge-icon">⚠️</span>
            <h3>Confirm Email Sending</h3>
          </div>
          {!isSending && (
            <button
              className="modal-close-btn"
              onClick={onClose}
              title="Close (Esc)"
              aria-label="Close"
            >
              &times;
            </button>
          )}
        </div>

        <div className="modal-body confirm-modal-body">
          <div className="confirm-prompt-banner">
            <p className="confirm-prompt-text">
              <strong>Are you sure you want to send this email?</strong>
            </p>
            <p className="confirm-sub-text">
              Please review the recipient details and message content carefully. Once sent, the email will be dispatched via your connected Gmail account.
            </p>
          </div>

          {error && (
            <div className="confirm-error-banner">
              <span className="error-icon">❌</span>
              <div className="error-details">
                <strong>Dispatch Failed:</strong> {error}
              </div>
            </div>
          )}

          <ReviewNotice recipients={[to, cc, bcc]} text={[subject, body].join(' ')} files={attachments} />
          <div className="confirm-review-card">
            <div className="review-row">
              <span className="review-label">To (Recipient):</span>
              <span className="review-value review-highlight-email">{to || '(No Recipient)'}</span>
            </div>

            {cc && cc.trim() && (
              <div className="review-row">
                <span className="review-label">CC:</span>
                <span className="review-value">{cc}</span>
              </div>
            )}

            {bcc && bcc.trim() && (
              <div className="review-row">
                <span className="review-label">BCC:</span>
                <span className="review-value">{bcc}</span>
              </div>
            )}

            <div className="review-row">
              <span className="review-label">Subject:</span>
              <span className="review-value review-subject">{subject || '(No Subject)'}</span>
            </div>

            <div className="review-row">
              <span className="review-label">Attachments:</span>
              <span className="review-value">
                {attachments && attachments.length > 0 ? (
                  <span className="attachment-chip-group">
                    {attachments.map((att, i) => (
                      <span key={i} className="confirm-att-chip">
                        📎 <bdi>{typeof att === 'string' ? att : att.name}</bdi>
                        {typeof att !== 'string' && <small> {att.type || 'Unknown type'} / {att.size.toLocaleString()} bytes</small>}
                      </span>
                    ))}
                  </span>
                ) : (
                  <span className="text-muted-italics">None</span>
                )}
              </span>
            </div>

            <div className="review-body-section">
              <span className="review-label">Email Body Preview:</span>
              <div className="review-body-box">
                {body ? (
                  <pre className="review-body-text">{body}</pre>
                ) : (
                  <span className="text-muted-italics">Empty message body</span>
                )}
              </div>
            </div>
          </div>
        </div>

        <div className="modal-footer confirm-modal-footer">
          <button
            type="button"
            className="btn-cancel"
            onClick={onClose}
            disabled={isSending}
          >
            Cancel / Edit
          </button>

          <button
            type="button"
            className="btn-confirm-send"
            onClick={onConfirmSend}
            disabled={isSending}
          >
            {isSending ? (
              <>
                <span className="spinner-btn"></span> Sending Email...
              </>
            ) : error ? (
              <>
                <span>🔄</span> Retry Send
              </>
            ) : (
              <>
                <span>🚀</span> Yes, Send Email
              </>
            )}
          </button>
        </div>
      </div>
    </div>
  );
}

