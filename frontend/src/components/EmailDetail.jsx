import React, { useState, useEffect, useRef } from 'react';
import AnalysisCards from './AnalysisCards';
import ConfirmSendModal from './ConfirmSendModal';
import ReplyModal from './ReplyModal';
import { sendEmail, fetchEmailDetail } from '../services/api';

export default function EmailDetail({
  email,
  onBack,
  folderName = 'inbox',
  onProcessEmail,
  onActionDecision,
  isProcessing,
  analysisResult,
  onReplyClick,
  onEmailSent,
  showToast,
  onMoveToTrash,
  onRestoreEmail,
  onDeletePermanently
}) {
  const [isStarred, setIsStarred] = useState(false);
  const [isPermDeleteConfirmOpen, setIsPermDeleteConfirmOpen] = useState(false);

  // Reply Modal Window State (opens dedicated popup window)
  const [isReplyModalOpen, setIsReplyModalOpen] = useState(false);

  // Inline Reply Editor States
  const [isReplyOpen, setIsReplyOpen] = useState(false);
  const [replyTo, setReplyTo] = useState('');
  const [replyCc, setReplyCc] = useState('');
  const [replyBcc, setReplyBcc] = useState('');
  const [showCcBcc, setShowCcBcc] = useState(false);
  const [replySubject, setReplySubject] = useState('');
  const [replyBody, setReplyBody] = useState('');
  const [replyAttachments, setReplyAttachments] = useState([]);
  const [isPreviewMode, setIsPreviewMode] = useState(false);
  const [isSendingReply, setIsSendingReply] = useState(false);
  const [isReplySent, setIsReplySent] = useState(false);

  // Confirmation Modal States
  const [isConfirmOpen, setIsConfirmOpen] = useState(false);
  const [confirmError, setConfirmError] = useState(null);

  const replyEditorRef = useRef(null);

  // Extract display name and raw email from sender string
  const getSenderDetails = (senderStr) => {
    if (!senderStr) return { name: 'Unknown Sender', email: '' };
    if (senderStr.includes('<')) {
      const parts = senderStr.split('<');
      const name = parts[0].replace(/["']/g, '').trim();
      const addr = parts[1].replace('>', '').trim();
      return { name: name || addr, email: addr };
    }
    return { name: senderStr, email: senderStr };
  };

  const senderDetails = getSenderDetails(email?.sender);
  const senderInitial = senderDetails.name.charAt(0).toUpperCase() || 'U';

  const [isLoadingFullEmail, setIsLoadingFullEmail] = useState(false);
  const [fullEmailData, setFullEmailData] = useState(null);
  const [viewHtmlMode, setViewHtmlMode] = useState(true);
  const [isAiPanelOpen, setIsAiPanelOpen] = useState(false); // Third panel toggle state

  // Reset or initialize state when email changes
  useEffect(() => {
    setIsAiPanelOpen(false);
  }, [email?.id]);

  // Fetch complete email body and HTML on-demand if not already populated
  useEffect(() => {
    if (email && email.id) {
      if (!email.has_full_body && (!email.body || email.body.length <= 250)) {
        setIsLoadingFullEmail(true);
        fetchEmailDetail(email.id)
          .then((res) => {
            if (res && res.email) {
              setFullEmailData(res.email);
              if (res.email.body_html) {
                setViewHtmlMode(true);
              }
            }
          })
          .catch((err) => console.warn('Could not fetch full email body on demand:'))
          .finally(() => setIsLoadingFullEmail(false));
      } else {
        setFullEmailData(null);
        setIsLoadingFullEmail(false);
        if (email.body_html) {
          setViewHtmlMode(true);
        }
      }
    }
  }, [email?.id]);

  const activeEmail = fullEmailData || email;

  const decodeHtmlEntities = (str) => {
    if (!str) return '';
    return str
      .replace(/&lt;/g, '<')
      .replace(/&gt;/g, '>')
      .replace(/&amp;/g, '&')
      .replace(/&quot;/g, '"')
      .replace(/&#39;/g, "'")
      .replace(/&nbsp;/g, ' ');
  };

  // Initialize or update reply fields when email or AI analysis results change
  useEffect(() => {
    if (email) {
      const sender = getSenderDetails(email.sender);
      setReplyTo(sender.email || email.sender || '');
      setReplySubject(
        email.subject && email.subject.toLowerCase().startsWith('re:')
          ? email.subject
          : `Re: ${email.subject || ''}`
      );
      setIsReplySent(false);
      setReplyBody('');
      setReplyCc('');
      setReplyBcc('');
      setReplyAttachments([]);
      setIsReplyOpen(false);
      setIsReplyModalOpen(false);
      setIsConfirmOpen(false);
    }
  }, [email?.id]);

  // When AI generates a smart reply, populate the draft and open the review card automatically
  useEffect(() => {
    if (analysisResult?.actions?.reply?.body) {
      setReplyBody(analysisResult.actions.reply.body);
      setIsReplyOpen(true);
      setIsReplySent(!!analysisResult.actions.reply.sent);
    }
  }, [email?.id, analysisResult?.actions?.reply?.body]);

  if (!email) {
    return (
      <section className="gmail-detail-empty">
        <div className="empty-content">
          <span className="empty-icon-lg">✉️</span>
          <h3>No email selected</h3>
          <button className="btn-back-to-inbox" onClick={onBack}>
            ← Back to {folderName.charAt(0).toUpperCase() + folderName.slice(1)}
          </button>
        </div>
      </section>
    );
  }

  const folderTitle = folderName.charAt(0).toUpperCase() + folderName.slice(1);

  const formatFullDate = (dateStr) => {
    if (!dateStr) return '';
    try {
      const d = new Date(dateStr);
      if (!isNaN(d.getTime())) {
        return (
          d.toLocaleDateString('en-US', {
            weekday: 'short',
            year: 'numeric',
            month: 'short',
            day: 'numeric'
          }) +
          ' at ' +
          d.toLocaleTimeString('en-US', {
            hour: 'numeric',
            minute: '2-digit',
            hour12: true
          })
        );
      }
    } catch {
      // fallback
    }
    return dateStr;
  };

  const handleOpenReplyModal = () => {
    setIsReplyModalOpen(true);
    setIsReplyOpen(true);
    setTimeout(() => {
      replyEditorRef.current?.scrollIntoView({ behavior: 'smooth' });
    }, 100);
  };

  const validateReplyForm = () => {
    if (!replyTo.trim() || !replySubject.trim() || !replyBody.trim()) {
      showToast?.('Please provide recipient, subject, and message body.', 'warning');
      return false;
    }

    const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
    const rawToRecipients = replyTo.split(/[,;]/).map((r) => r.trim()).filter(Boolean);
    if (rawToRecipients.length === 0) {
      showToast?.('Please enter a valid recipient email address.', 'warning');
      return false;
    }
    for (const recipient of rawToRecipients) {
      if (!emailRegex.test(recipient)) {
        if (!recipient.includes('@')) {
          showToast?.(
            `Invalid recipient "${recipient}". Did you accidentally type a comma (',') instead of a dot ('.')?`,
            'error'
          );
        } else {
          showToast?.(`Invalid email address format: "${recipient}".`, 'error');
        }
        return false;
      }
    }

    if (replyCc && replyCc.trim()) {
      const rawCc = replyCc.split(/[,;]/).map((r) => r.trim()).filter(Boolean);
      for (const c of rawCc) {
        if (!emailRegex.test(c)) {
          showToast?.(`Invalid CC email address format: "${c}".`, 'error');
          return false;
        }
      }
    }

    if (replyBcc && replyBcc.trim()) {
      const rawBcc = replyBcc.split(/[,;]/).map((r) => r.trim()).filter(Boolean);
      for (const b of rawBcc) {
        if (!emailRegex.test(b)) {
          showToast?.(`Invalid BCC email address format: "${b}".`, 'error');
          return false;
        }
      }
    }

    return true;
  };

  const handleSendReplyClick = () => {
    if (!validateReplyForm()) return;
    setConfirmError(null);
    setIsConfirmOpen(true);
  };

  const handleConfirmSendReply = async () => {
    setIsSendingReply(true);
    setConfirmError(null);
    try {
      const payload = {
        to: replyTo,
        subject: replySubject,
        body: replyBody,
        cc: replyCc.trim() || null,
        bcc: replyBcc.trim() || null,
        attachments: replyAttachments,
        in_reply_to: email.message_id_header,
        thread_id: email.thread_id
      };

      const res = await sendEmail(payload);
      setIsReplySent(true);
      setIsConfirmOpen(false);
      showToast?.('Email dispatched and saved to Sent mailbox successfully!', 'success');

      if (onEmailSent) {
        await onEmailSent(res.email);
      }
    } catch (err) {
      setConfirmError(err.message || 'Failed to dispatch email via Gmail API.');
      showToast?.(`Failed to send email: ${err.message}`, 'error');
    } finally {
      setIsSendingReply(false);
    }
  };

  const handleFileChange = (e) => {
    if (e.target.files) {
      const filesArray = Array.from(e.target.files);
      setReplyAttachments((prev) => [...prev, ...filesArray]);
    }
  };

  const handleRemoveAttachment = (index) => {
    setReplyAttachments((prev) => prev.filter((_, i) => i !== index));
  };

  return (
    <main className="gmail-detail-container">
      {/* 1. Top Detail Action Toolbar */}
      <div className="detail-toolbar">
        <div className="toolbar-left-group">
          <button
            className="btn-back-to-inbox"
            onClick={onBack}
            title={`Back to ${folderTitle}`}
          >
            <span className="back-arrow-icon">←</span>
            <span className="back-label">Back to {folderTitle}</span>
          </button>

          {folderName !== 'trash' ? (
            <button
              type="button"
              className="btn-detail-trash"
              onClick={() => onMoveToTrash && onMoveToTrash(email.id)}
              title="Move this email to Trash"
            >
              <span>🗑️</span>
              <span>Move to Trash</span>
            </button>
          ) : (
            <>
              <button
                type="button"
                className="btn-detail-restore"
                onClick={() => {
                  onRestoreEmail && onRestoreEmail(email.id);
                  onBack();
                }}
                title="Restore email back to Inbox"
              >
                <span>♻️</span>
                <span>Restore to Inbox</span>
              </button>

              {email.db_id != null && (
              <button
                type="button"
                className="btn-detail-perm-delete"
                onClick={() => setIsPermDeleteConfirmOpen(true)}
                title="Permanently delete this email"
              >
                <span>❌</span>
                <span>Delete Permanently</span>
              </button>
              )}
            </>
          )}
        </div>

        <div className="toolbar-right-group">
          {analysisResult && (
            <button
              type="button"
              className={`btn-ai-insights-toggle ${isAiPanelOpen ? 'active' : ''}`}
              onClick={() => setIsAiPanelOpen(!isAiPanelOpen)}
              title="Toggle AI Executive Copilot Analysis Panel"
            >
              <span>✨</span> {isAiPanelOpen ? 'Hide Insights' : 'AI Insights'}
            </button>
          )}

          <button
            className={`btn-primary-ai ${isProcessing ? 'loading' : ''} ${isAiPanelOpen ? 'active' : ''}`}
            onClick={() => {
              setIsAiPanelOpen(true);
              onProcessEmail(email);
            }}
            disabled={isProcessing}
            title="Run AI Copilot Analysis"
          >
            {isProcessing ? (
              <>
                <span className="spinner-btn"></span> Analyzing...
              </>
            ) : (
              <>
                <span>⚡</span> Run AI Analysis
              </>
            )}
          </button>

          <button
            type="button"
            className="btn-reply-header"
            onClick={() => {
              setIsReplyOpen(true);
              setTimeout(() => {
                replyEditorRef.current?.scrollIntoView({ behavior: 'smooth' });
              }, 120);
            }}
            title="Reply to this email"
          >
            <span>↩</span> Reply
          </button>
        </div>
      </div>

      {/* 2. Structured Three-Panel Layout Body (Center mail area + Right AI Copilot panel) */}
      <div className="detail-two-column-layout">
        {/* Center: Main Email Reading & Inline Reply Area */}
        <div className="detail-scrollable-body">
          {/* Subject Header */}
          <div className="detail-subject-header">
            <h1 className="detail-subject-title">
              {email.subject || '(No Subject)'}
            </h1>
            <span className="detail-folder-tag">{folderTitle}</span>
          </div>

        {/* Sender & Recipient Metadata Card (Gmail style) */}
        <div className="detail-sender-row">
          <div className="sender-avatar">
            {senderInitial}
          </div>

          <div className="sender-meta-info">
            <div className="sender-line">
              <span className="sender-display-name">{senderDetails.name}</span>
              {senderDetails.email && (
                <span className="sender-email-address">&lt;{senderDetails.email}&gt;</span>
              )}
            </div>
            <div className="recipient-line">
              to <span className="recipient-tag">{email.to || 'me'}</span>
            </div>
          </div>

          <div className="detail-timestamp-right">
            {formatFullDate(email.date)}
          </div>
        </div>

        {/* Email Body */}
        <div className="detail-body-card">
          <div className="body-view-controls">
            <div className="body-controls-left">
              {isLoadingFullEmail ? (
                <span className="body-loading-indicator">
                  <span className="spinner-btn-sm"></span> Loading full message content...
                </span>
              ) : (
                <span className="body-status-info">
                  {activeEmail?.body_html ? '✓ Complete HTML Message' : '✓ Full Message Content'}
                </span>
              )}
            </div>
            {activeEmail?.body_html && (
              <div className="view-mode-toggle-group">
                <button
                  type="button"
                  className={`toggle-tab-btn ${viewHtmlMode ? 'active' : ''}`}
                  onClick={() => setViewHtmlMode(true)}
                  title="Display formatted rich HTML email"
                >
                  🌐 Rich HTML
                </button>
                <button
                  type="button"
                  className={`toggle-tab-btn ${!viewHtmlMode ? 'active' : ''}`}
                  onClick={() => setViewHtmlMode(false)}
                  title="Display plain text format"
                >
                  📄 Plain Text
                </button>
              </div>
            )}
          </div>

          {viewHtmlMode && activeEmail?.body_html ? (
            <div className="email-html-container">
              <iframe
                title="Email Content"
                className="email-html-iframe"
                sandbox="allow-same-origin allow-popups"
                srcDoc={`
                  <!DOCTYPE html>
                  <html>
                    <head>
                      <meta charset="utf-8">
                      <style>
                        body {
                          margin: 0;
                          padding: 18px;
                          font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
                          font-size: 14.5px;
                          line-height: 1.6;
                          color: #1e293b;
                          background: #ffffff;
                          word-break: break-word;
                        }
                        img { max-width: 100%; height: auto; }
                        table { max-width: 100%; border-collapse: collapse; }
                        a { color: #2563eb; }
                        p { margin-top: 0; margin-bottom: 1em; }
                      </style>
                    </head>
                    <body>
                      ${activeEmail.body_html}
                    </body>
                  </html>
                `}
                onLoad={(e) => {
                  try {
                    const doc = e.target.contentWindow.document;
                    const height = Math.max(doc.body.scrollHeight, doc.documentElement.scrollHeight, 250);
                    e.target.style.height = `${height + 25}px`;
                  } catch (err) {
                    e.target.style.height = '600px';
                  }
                }}
              />
            </div>
          ) : activeEmail?.body ? (
            <div className="email-body-text">
              {decodeHtmlEntities(activeEmail.body)}
            </div>
          ) : (
            <p className="email-body-empty">No message content available.</p>
          )}

          {/* Quick Action Buttons (shown when reply card is closed) */}
          {!isReplyOpen && (
            <div className="detail-reply-action-bar">
              <button
                className="btn-quick-reply"
                onClick={handleOpenReplyModal}
              >
                <span>↩</span> Reply
              </button>
              <button
                className="btn-quick-reply"
                onClick={() => onReplyClick && onReplyClick()}
              >
                <span>↪</span> Forward
              </button>
            </div>
          )}
        </div>

        {/* Inline AI Reply & Review Card (Matches User Request & Screenshots) */}
        {isReplyOpen && (
          <div className="inline-reply-card" ref={replyEditorRef}>
            <div className="inline-reply-header">
              <div className="reply-header-left">
                <span className="reply-icon">↩</span>
                <span className="reply-target-text">
                  Replying to <strong>{senderDetails.name}</strong> &lt;{replyTo}&gt;
                </span>
              </div>
              <div className="reply-header-actions">
                <button
                  type="button"
                  className="btn-regen-ai"
                  onClick={() => onProcessEmail(email)}
                  disabled={isProcessing}
                  title="Re-run AI Copilot to generate fresh response"
                >
                  ✨ Regenerate with AI
                </button>
              </div>
            </div>

            {isReplySent ? (
              <div className="reply-sent-success-box">
                <span className="sent-check-icon">✓</span>
                <div>
                  <strong>Email Dispatched!</strong>
                  <p>Your reply was sent via Gmail API and saved to your Sent mailbox.</p>
                </div>
                <button
                  type="button"
                  className="btn-secondary-sm"
                  onClick={() => {
                    setIsReplySent(false);
                    setReplyBody('');
                  }}
                >
                  Compose Another Reply
                </button>
              </div>
            ) : (
              <div className="inline-reply-body">
                {/* Editable Recipients Row */}
                <div className="reply-fields-grid">
                  <div className="reply-field-row">
                    <span className="reply-field-label">To:</span>
                    <input
                      type="text"
                      className="reply-input-clean"
                      value={replyTo}
                      onChange={(e) => setReplyTo(e.target.value)}
                      placeholder="recipient@example.com"
                    />
                    <button
                      type="button"
                      className="btn-link-subtle"
                      onClick={() => setShowCcBcc(!showCcBcc)}
                    >
                      {showCcBcc ? '− Hide Cc/Bcc' : '+ Cc / Bcc'}
                    </button>
                  </div>

                  {showCcBcc && (
                    <div className="reply-cc-bcc-row">
                      <div className="reply-field-row">
                        <span className="reply-field-label">Cc:</span>
                        <input
                          type="text"
                          className="reply-input-clean"
                          value={replyCc}
                          onChange={(e) => setReplyCc(e.target.value)}
                          placeholder="cc@example.com"
                        />
                      </div>
                      <div className="reply-field-row">
                        <span className="reply-field-label">Bcc:</span>
                        <input
                          type="text"
                          className="reply-input-clean"
                          value={replyBcc}
                          onChange={(e) => setReplyBcc(e.target.value)}
                          placeholder="bcc@example.com"
                        />
                      </div>
                    </div>
                  )}

                  <div className="reply-field-row">
                    <span className="reply-field-label">Subject:</span>
                    <input
                      type="text"
                      className="reply-input-clean"
                      value={replySubject}
                      onChange={(e) => setReplySubject(e.target.value)}
                      placeholder="Subject"
                    />
                  </div>

                  {/* Attachments Section */}
                  <div className="reply-field-row attachments-row">
                    <span className="reply-field-label">Attachments:</span>
                    <div className="reply-att-controls">
                      <label className="btn-attach-file-sm">
                        📎 Add Attachment
                        <input
                          type="file"
                          multiple
                          style={{ display: 'none' }}
                          onChange={handleFileChange}
                        />
                      </label>
                      {replyAttachments.length > 0 ? (
                        <div className="attachments-pill-list">
                          {replyAttachments.map((att, i) => (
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
                        <span className="text-muted-sm">No attachments added</span>
                      )}
                    </div>
                  </div>
                </div>

                {/* Body Mode Switch & Editor */}
                <div className="reply-editor-wrapper">
                  <div className="editor-mode-tab-bar">
                    <span className="editor-mode-label">Email Body & Preview:</span>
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
                    <div className="reply-preview-pane">
                      <div className="reply-preview-meta">
                        <div><strong>To:</strong> {replyTo}</div>
                        {replyCc && <div><strong>Cc:</strong> {replyCc}</div>}
                        {replyBcc && <div><strong>Bcc:</strong> {replyBcc}</div>}
                        <div><strong>Subject:</strong> {replySubject}</div>
                      </div>
                      <div className="reply-preview-body">
                        {replyBody ? (
                          <pre>{replyBody}</pre>
                        ) : (
                          <span className="text-muted-italics">Empty reply draft.</span>
                        )}
                      </div>
                    </div>
                  ) : (
                    <textarea
                      className="reply-textarea"
                      rows={9}
                      placeholder="Type your reply or click 'Run AI Copilot' to auto-draft..."
                      value={replyBody}
                      onChange={(e) => setReplyBody(e.target.value)}
                    ></textarea>
                  )}
                </div>

                {/* Footer Action Bar with Send, Edit, Cancel */}
                <div className="inline-reply-footer">
                  <div className="reply-footer-left">
                    <button
                      type="button"
                      className="btn-send-reply"
                      onClick={handleSendReplyClick}
                      disabled={isSendingReply}
                    >
                      🚀 Send Email
                    </button>

                    {isPreviewMode ? (
                      <button
                        type="button"
                        className="btn-edit-toggle"
                        onClick={() => setIsPreviewMode(false)}
                      >
                        ✏️ Edit Email
                      </button>
                    ) : (
                      <button
                        type="button"
                        className="btn-preview-toggle"
                        onClick={() => setIsPreviewMode(true)}
                      >
                        👁️ Preview
                      </button>
                    )}

                    <button
                      type="button"
                      className="btn-discard-reply"
                      onClick={() => setIsReplyOpen(false)}
                    >
                      Cancel / Discard
                    </button>
                  </div>

                  <div className="reply-footer-right">
                    <span className="confirm-notice-text">
                      ⚠️ Will ask for final confirmation before sending
                    </span>
                  </div>
                </div>
              </div>
            )}
          </div>
        )}

        </div>

        {/* Right Panel (Third Panel): AI Executive Copilot Analysis (opens only on click) */}
        {isAiPanelOpen && (
          <aside className="detail-ai-right-panel">
            <div className="ai-panel-header">
              <div className="ai-panel-title">
                <span className="ai-panel-spark">✨</span>
                <span>EXECUTIVE COPILOT ANALYSIS</span>
              </div>
              <div className="ai-panel-actions">
                <button
                  type="button"
                  className="btn-reanalyze"
                  onClick={() => onProcessEmail(email)}
                  disabled={isProcessing}
                  title="Re-analyze email with AI"
                >
                  🔄 Re-analyze
                </button>
                <button
                  type="button"
                  className="btn-close-ai-panel"
                  onClick={() => setIsAiPanelOpen(false)}
                  title="Close AI panel"
                >
                  ✕
                </button>
              </div>
            </div>

            <div className="ai-panel-content">
              {isProcessing ? (
                <div className="ai-panel-loading">
                  <span className="spinner-btn-lg"></span>
                  <h4>Synthesizing AI Copilot Analysis...</h4>
                  <p>Extracting action items, evaluating urgency, and preparing proposals for review.</p>
                </div>
              ) : (
                <AnalysisCards
                  analysisResult={analysisResult}
                  onOpenReply={handleOpenReplyModal}
                  onActionDecision={(actionId, decision) => onActionDecision(email.id, actionId, decision)}
                />
              )}
            </div>
          </aside>
        )}
      </div>

      {/* Dedicated Review & Send Reply Modal Window (Pops up when clicking Review & Send Reply) */}
      <ReplyModal
        isOpen={isReplyModalOpen}
        onClose={() => setIsReplyModalOpen(false)}
        email={email}
        initialBody={analysisResult?.actions?.reply?.body || replyBody || ''}
        onEmailSent={onEmailSent}
        showToast={showToast}
      />

      {/* Confirmation Step Before Dispatching Reply */}
      <ConfirmSendModal
        isOpen={isConfirmOpen}
        onClose={() => setIsConfirmOpen(false)}
        onConfirmSend={handleConfirmSendReply}
        isSending={isSendingReply}
        error={confirmError}
        emailData={{
          to: replyTo,
          cc: replyCc,
          bcc: replyBcc,
          subject: replySubject,
          body: replyBody,
          attachments: replyAttachments
        }}
      />

      {/* Confirmation Modal for Permanent Deletion in Detail View */}
      {isPermDeleteConfirmOpen && (
        <div className="modal-overlay" onClick={() => setIsPermDeleteConfirmOpen(false)}>
          <div className="confirm-perm-modal" onClick={(e) => e.stopPropagation()}>
            <div className="confirm-perm-header">
              <span className="confirm-perm-icon">⚠️</span>
              <h3>Delete Email Permanently?</h3>
            </div>
            <div className="confirm-perm-body">
              <p>Are you sure you want to permanently delete this email? This action cannot be undone.</p>
            </div>
            <div className="confirm-perm-footer">
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setIsPermDeleteConfirmOpen(false)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn-danger-confirm"
                onClick={() => {
                  setIsPermDeleteConfirmOpen(false);
                  onDeletePermanently && onDeletePermanently([email.id]);
                  onBack();
                }}
              >
                Delete Forever
              </button>
            </div>
          </div>
        </div>
      )}
    </main>
  );
}
