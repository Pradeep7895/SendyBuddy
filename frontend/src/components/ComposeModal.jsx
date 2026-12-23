import React, { useState } from 'react';
import { composeDraft, sendEmail } from '../services/api';
import ConfirmSendModal from './ConfirmSendModal';

export default function ComposeModal({ isOpen, onClose, onEmailSent, showToast }) {
  const [to, setTo] = useState('');
  const [cc, setCc] = useState('');
  const [bcc, setBcc] = useState('');
  const [showCcBcc, setShowCcBcc] = useState(false);
  const [subject, setSubject] = useState('');
  const [notes, setNotes] = useState('');
  const [body, setBody] = useState('');
  const [attachments, setAttachments] = useState([]);
  const [isDrafting, setIsDrafting] = useState(false);
  const [isSending, setIsSending] = useState(false);
  const [isPreviewMode, setIsPreviewMode] = useState(false);
  const [emailLength, setEmailLength] = useState('medium'); // 'short' | 'medium' | 'detailed'

  // Confirmation dialog state
  const [isConfirmOpen, setIsConfirmOpen] = useState(false);
  const [sendError, setSendError] = useState(null);

  // Close on Escape key
  React.useEffect(() => {
    const handleKeyDown = (e) => {
      if (e.key === 'Escape' && isOpen && !isSending && !isConfirmOpen) {
        onClose();
      }
    };
    if (isOpen) {
      window.addEventListener('keydown', handleKeyDown);
    }
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, isSending, isConfirmOpen, onClose]);

  if (!isOpen) return null;

  const handleAutoGenerate = async () => {
    if (!subject.trim()) {
      showToast('Please enter an email subject first to guide AI generation.', 'warning');
      return;
    }
    setIsDrafting(true);
    try {
      const res = await composeDraft(subject, to, notes, emailLength);
      setBody(res.draft || '');
      const modeLabel = res.mode === 'ai' ? 'AI' : 'Template';
      showToast(`${modeLabel} draft generated (${emailLength} format)!`, 'success');
      setIsPreviewMode(false); // keep in editor so user can edit
    } catch (err) {
      showToast(`Failed to generate draft: ${err.message}`, 'error');
    } finally {
      setIsDrafting(false);
    }
  };

  const validateEmails = () => {
    if (!to.trim() || !subject.trim() || !body.trim()) {
      showToast('Please fill in recipient, subject, and body before sending.', 'warning');
      return false;
    }

    const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
    const rawToRecipients = to.split(/[,;]/).map((r) => r.trim()).filter(Boolean);
    if (rawToRecipients.length === 0) {
      showToast('Please enter a valid recipient email address.', 'warning');
      return false;
    }
    for (const recipient of rawToRecipients) {
      if (!emailRegex.test(recipient)) {
        if (!recipient.includes('@')) {
          showToast(`Invalid recipient "${recipient}". Did you accidentally type a comma (',') instead of a dot ('.')?`, 'error');
        } else {
          showToast(`Invalid email address format: "${recipient}".`, 'error');
        }
        return false;
      }
    }

    if (cc && cc.trim()) {
      const rawCc = cc.split(/[,;]/).map((r) => r.trim()).filter(Boolean);
      for (const c of rawCc) {
        if (!emailRegex.test(c)) {
          showToast(`Invalid CC email address format: "${c}".`, 'error');
          return false;
        }
      }
    }

    if (bcc && bcc.trim()) {
      const rawBcc = bcc.split(/[,;]/).map((r) => r.trim()).filter(Boolean);
      for (const b of rawBcc) {
        if (!emailRegex.test(b)) {
          showToast(`Invalid BCC email address format: "${b}".`, 'error');
          return false;
        }
      }
    }

    return true;
  };

  const handleOpenConfirm = () => {
    if (!validateEmails()) return;
    setSendError(null);
    setIsConfirmOpen(true);
  };

  const handleConfirmSend = async () => {
    setIsSending(true);
    setSendError(null);
    try {
      const payload = {
        to,
        subject,
        body,
        cc: cc.trim() || null,
        bcc: bcc.trim() || null,
        attachments: attachments
      };

      const res = await sendEmail(payload);
      showToast('Email dispatched and saved to Sent mailbox successfully!', 'success');
      if (onEmailSent) {
        await onEmailSent(res.email);
      }
      setIsConfirmOpen(false);
      onClose();

      // Reset form
      setTo('');
      setCc('');
      setBcc('');
      setShowCcBcc(false);
      setSubject('');
      setNotes('');
      setBody('');
      setAttachments([]);
      setIsPreviewMode(false);
    } catch (err) {
      setSendError(err.message || 'Failed to dispatch email via Gmail API.');
      showToast(`Failed to send email: ${err.message}`, 'error');
    } finally {
      setIsSending(false);
    }
  };

  const handleFileChange = (e) => {
    if (e.target.files) {
      const filesArray = Array.from(e.target.files);
      setAttachments((prev) => [...prev, ...filesArray]);
    }
  };

  const handleRemoveAttachment = (index) => {
    setAttachments((prev) => prev.filter((_, i) => i !== index));
  };

  return (
    <>
      <div className="modal-overlay" onClick={onClose}>
        <div className="modal-content" onClick={(e) => e.stopPropagation()}>
          <div className="modal-header">
            <div className="compose-modal-title-row">
              <span className="compose-modal-icon">⚡</span>
              <h3>Compose Email with AI Assistant</h3>
            </div>
            <button
              className="modal-close-btn"
              onClick={onClose}
              title="Close (Esc)"
              aria-label="Close"
            >
              &times;
            </button>
          </div>

          <div className="modal-body">
            {/* Recipient Row */}
            <div className="form-group">
              <div className="label-with-action">
                <label>To (Recipient):</label>
                <button
                  type="button"
                  className="btn-link-subtle"
                  onClick={() => setShowCcBcc(!showCcBcc)}
                >
                  {showCcBcc ? '− Hide Cc/Bcc' : '+ Cc / Bcc'}
                </button>
              </div>
              <input
                type="email"
                placeholder="recipient@example.com (comma separated for multiple)"
                value={to}
                onChange={(e) => setTo(e.target.value)}
              />
            </div>

            {/* Optional CC & BCC Fields */}
            {showCcBcc && (
              <div className="cc-bcc-row">
                <div className="form-group half-width">
                  <label>Cc:</label>
                  <input
                    type="text"
                    placeholder="cc@example.com"
                    value={cc}
                    onChange={(e) => setCc(e.target.value)}
                  />
                </div>
                <div className="form-group half-width">
                  <label>Bcc:</label>
                  <input
                    type="text"
                    placeholder="bcc@example.com"
                    value={bcc}
                    onChange={(e) => setBcc(e.target.value)}
                  />
                </div>
              </div>
            )}

            {/* Subject */}
            <div className="form-group">
              <label>Subject:</label>
              <input
                type="text"
                placeholder="e.g. Project Sprint Status & Q4 Review"
                value={subject}
                onChange={(e) => setSubject(e.target.value)}
              />
            </div>

            {/* AI Directives / Notes */}
            <div className="form-group">
              <label>Optional Context / Instructions for AI:</label>
              <input
                type="text"
                placeholder="e.g., mention that the release is on track and request confirmation for Tuesday 3pm"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
              />
            </div>

            {/* Email Length Option Selector */}
            <div className="ai-length-selector-container">
              <div className="ai-length-header">
                <span className="ai-length-label">📏 Email Length:</span>
                <span className="ai-length-desc">
                  {emailLength === 'short' && '1–2 concise paragraphs, straight to the point'}
                  {emailLength === 'medium' && '2–3 structured paragraphs with context, details & next steps (Default)'}
                  {emailLength === 'detailed' && '3–4 comprehensive paragraphs with action items & breakdown'}
                </span>
              </div>
              <div className="ai-length-pill-group">
                <button
                  type="button"
                  className={`length-pill-btn ${emailLength === 'short' ? 'active' : ''}`}
                  onClick={() => setEmailLength('short')}
                  title="1-2 concise paragraphs (~60-120 words)"
                >
                  ⚡ Short
                </button>
                <button
                  type="button"
                  className={`length-pill-btn ${emailLength === 'medium' ? 'active' : ''}`}
                  onClick={() => setEmailLength('medium')}
                  title="2-3 well-structured paragraphs with background and next steps (Default standard)"
                >
                  📄 Medium (Default)
                </button>
                <button
                  type="button"
                  className={`length-pill-btn ${emailLength === 'detailed' ? 'active' : ''}`}
                  onClick={() => setEmailLength('detailed')}
                  title="3-4 detailed paragraphs or bullet points with full context (~250-450 words)"
                >
                  📑 Detailed
                </button>
              </div>
            </div>

            {/* Auto Generate Button */}
            <div className="ai-draft-action-row">
              <button
                type="button"
                className="btn-auto-draft"
                onClick={handleAutoGenerate}
                disabled={isDrafting}
              >
                {isDrafting ? '🤖 Synthesizing AI Draft...' : '✨ Auto-Generate Body using AI'}
              </button>
              <span className="hint-text">
                Generates a {emailLength} draft tailored to your subject & instructions
              </span>
            </div>

            {/* Attachments Section */}
            <div className="form-group attachments-form-group">
              <div className="attachments-label-row">
                <label>Attachments (if any):</label>
                <label className="btn-attach-file">
                  📎 Add Attachment
                  <input
                    type="file"
                    multiple
                    style={{ display: 'none' }}
                    onChange={handleFileChange}
                  />
                </label>
              </div>
              {attachments.length > 0 ? (
                <div className="attachments-pill-list">
                  {attachments.map((att, i) => (
                    <span key={i} className="attachment-chip">
                      📎 {typeof att === 'string' ? att : att.name}
                      <button
                        type="button"
                        className="btn-remove-att"
                        onClick={() => handleRemoveAttachment(i)}
                        title="Remove attachment"
                      >
                        ✕
                      </button>
                    </span>
                  ))}
                </div>
              ) : (
                <span className="text-muted-sm">No files attached</span>
              )}
            </div>

            {/* Body & Mode Toggle (Edit vs Preview) */}
            <div className="form-group">
              <div className="label-with-action">
                <label>Email Body & Draft Preview:</label>
                <div className="view-mode-toggle-group">
                  <button
                    type="button"
                    className={`toggle-tab-btn ${!isPreviewMode ? 'active' : ''}`}
                    onClick={() => setIsPreviewMode(false)}
                  >
                    ✏️ Edit Email
                  </button>
                  <button
                    type="button"
                    className={`toggle-tab-btn ${isPreviewMode ? 'active' : ''}`}
                    onClick={() => setIsPreviewMode(true)}
                  >
                    👁️ Preview Screen
                  </button>
                </div>
              </div>

              {isPreviewMode ? (
                <div className="compose-preview-card">
                  <div className="preview-meta-header">
                    <div><strong>To:</strong> {to || <span className="text-muted-italics">Empty</span>}</div>
                    {cc && <div><strong>Cc:</strong> {cc}</div>}
                    {bcc && <div><strong>Bcc:</strong> {bcc}</div>}
                    <div><strong>Subject:</strong> {subject || <span className="text-muted-italics">Empty</span>}</div>
                  </div>
                  <div className="preview-body-rendered">
                    {body ? <pre>{body}</pre> : <span className="text-muted-italics">No message body composed yet.</span>}
                  </div>
                </div>
              ) : (
                <textarea
                  rows={6}
                  placeholder="Type your message or click 'Auto-Generate Body using AI' above..."
                  value={body}
                  onChange={(e) => setBody(e.target.value)}
                ></textarea>
              )}
            </div>
          </div>

          <div className="modal-footer">
            <button
              type="button"
              className="btn-secondary"
              onClick={onClose}
              disabled={isSending}
            >
              Cancel
            </button>

            {isPreviewMode ? (
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setIsPreviewMode(false)}
                disabled={isSending}
              >
                ✏️ Edit Email
              </button>
            ) : (
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setIsPreviewMode(true)}
                disabled={isSending}
              >
                👁️ Preview
              </button>
            )}

            <button
              type="button"
              className="btn-primary-send"
              onClick={handleOpenConfirm}
              disabled={isSending || isDrafting}
            >
              📤 Send Email
            </button>
          </div>
        </div>
      </div>

      {/* Confirmation Step Before Dispatching */}
      <ConfirmSendModal
        isOpen={isConfirmOpen}
        onClose={() => setIsConfirmOpen(false)}
        onConfirmSend={handleConfirmSend}
        isSending={isSending}
        error={sendError}
        emailData={{
          to,
          cc,
          bcc,
          subject,
          body,
          attachments
        }}
      />
    </>
  );
}
