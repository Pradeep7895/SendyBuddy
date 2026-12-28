import React, { useState } from 'react';
import { canDeleteLocal, confirmedIds } from '../mailboxOutcomes.js';

export default function EmailList({
  emails,
  onSelectEmail,
  isLoading,
  isBackgroundFetching,
  onRefresh,
  onLoadMore,
  folderName,
  onMoveToTrash,
  onRestoreEmail,
  onDeletePermanently,
  mailboxBusy
}) {
  const [searchTerm, setSearchTerm] = useState('');
  const [selectedIds, setSelectedIds] = useState(new Set());
  const [starredIds, setStarredIds] = useState(new Set());
  const [activeTab, setActiveTab] = useState('primary'); // 'primary' | 'promotions' | 'social'
  const [confirmDialog, setConfirmDialog] = useState(null); // { title, message, onConfirm }
  const applySelection = async (operation) => {
    const result = await operation(Array.from(selectedIds));
    const confirmed = confirmedIds(result);
    setSelectedIds(previous => new Set([...previous].filter(id => !confirmed.has(id))));
  };

  const filteredEmails = emails.filter((e) => {
    const q = searchTerm.toLowerCase();
    return (
      (e.subject && e.subject.toLowerCase().includes(q)) ||
      (e.sender && e.sender.toLowerCase().includes(q)) ||
      (e.preview && e.preview.toLowerCase().includes(q)) ||
      (e.body && e.body.toLowerCase().includes(q))
    );
  });

  const allSelected = filteredEmails.length > 0 && filteredEmails.every((e) => selectedIds.has(e.id));

  const toggleSelectAll = (e) => {
    e.stopPropagation();
    if (allSelected) {
      setSelectedIds(new Set());
    } else {
      setSelectedIds(new Set(filteredEmails.map((em) => em.id)));
    }
  };

  const toggleSelectOne = (e, id) => {
    e.stopPropagation();
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) {
        next.delete(id);
      } else {
        next.add(id);
      }
      return next;
    });
  };

  const toggleStar = (e, id) => {
    e.stopPropagation();
    setStarredIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) {
        next.delete(id);
      } else {
        next.add(id);
      }
      return next;
    });
  };

  const formatSender = (senderStr) => {
    if (!senderStr) return 'Unknown';
    if (senderStr.includes('<')) {
      const name = senderStr.split('<')[0].replace(/["']/g, '').trim();
      if (name) return name;
      const email = senderStr.match(/<([^>]+)>/);
      if (email) return email[1];
    }
    return senderStr;
  };

  const formatEmailDateTime = (dateStr) => {
    if (!dateStr) return '';
    try {
      const d = new Date(dateStr);
      if (!isNaN(d.getTime())) {
        const datePart = d.toLocaleDateString('en-US', {
          month: 'short',
          day: 'numeric'
        });
        const timePart = d.toLocaleTimeString('en-US', {
          hour: 'numeric',
          minute: '2-digit',
          hour12: true
        });
        return `${datePart}, ${timePart}`;
      }
    } catch {
      // fallback
    }
    return dateStr.split(' ').slice(0, 4).join(' ');
  };

  const cleanSnippet = (email) => {
    const raw = email.snippet || email.preview || email.body || '';
    return raw.replace(/(\r\n|\n|\r)/gm, ' ').trim();
  };

  const folderTitle = folderName.charAt(0).toUpperCase() + folderName.slice(1);

  return (
    <main className="gmail-inbox-container">
      {isBackgroundFetching && <div className="gmail-top-progressbar" />}
      {/* Top Header & Search Bar */}
      <header className="gmail-top-header">
        <div className="gmail-search-wrapper">
          <span className="search-icon">🔍</span>
          <input
            type="text"
            className="gmail-search-input"
            placeholder={`Search in ${folderTitle}... (sender, subject, keywords)`}
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
          />
          {searchTerm && (
            <button
              className="clear-search-btn"
              onClick={() => setSearchTerm('')}
              title="Clear search"
            >
              ✕
            </button>
          )}
        </div>
      </header>

      {/* Gmail Action Toolbar */}
      <div className="gmail-toolbar">
        <div className="toolbar-left-actions">
          <label className="gmail-checkbox-label" title="Select all">
            <input
              type="checkbox"
              className="gmail-checkbox"
              checked={allSelected}
              onChange={toggleSelectAll}
            />
          </label>

          <button
            className={`toolbar-btn ${isLoading ? 'spinning' : ''}`}
            onClick={onRefresh}
            title="Refresh"
            disabled={isLoading}
          >
            ↻
          </button>

          {/* Non-Trash Mailbox: Move to Trash */}
          {selectedIds.size > 0 && folderName !== 'trash' && (
            <button
              type="button"
              className="toolbar-btn btn-trash-bulk"
              disabled={mailboxBusy}
              onClick={() => {
                if (onMoveToTrash) {
                  applySelection(onMoveToTrash);
                }
              }}
              title={`Move ${selectedIds.size} selected email(s) to Trash`}
            >
              <span className="btn-trash-icon">🗑️</span>
              <span className="trash-count-label">Move to Trash ({selectedIds.size})</span>
            </button>
          )}

          {/* Trash Mailbox: Bulk Restore & Permanent Delete */}
          {folderName === 'trash' && selectedIds.size > 0 && (
            <>
              <button
                type="button"
                className="toolbar-btn btn-restore-bulk"
                disabled={mailboxBusy}
                onClick={() => {
                  if (onRestoreEmail) {
                    applySelection(onRestoreEmail);
                  }
                }}
                title={`Restore ${selectedIds.size} selected email(s); Gmail determines their labels`}
              >
                <span>♻️</span>
                <span className="btn-action-label">Restore ({selectedIds.size})</span>
              </button>

              {Array.from(selectedIds).every(id => canDeleteLocal(emails.find(email => email.id === id))) && (
              <button
                type="button"
                className="toolbar-btn btn-perm-delete-bulk"
                disabled={mailboxBusy}
                onClick={() => {
                  setConfirmDialog({
                    title: 'Delete Selected Local Copies?',
                    message: `Permanently delete ${selectedIds.size} local copies? Gmail originals remain unchanged. This cannot be undone.`,
                    onConfirm: () => {
                      if (onDeletePermanently) {
                        applySelection(onDeletePermanently);
                      }
                      setConfirmDialog(null);
                    }
                  });
                }}
                title={`Permanently delete ${selectedIds.size} selected email(s)`}
              >
                <span>❌</span>
                <span className="btn-action-label">Delete local copies ({selectedIds.size})</span>
              </button>
              )}
            </>
          )}

          {/* Trash Mailbox: Empty Trash Now / Delete All */}
          {folderName === 'trash' && (
            <a className="toolbar-btn" href="https://mail.google.com/mail/#trash" target="_blank" rel="noreferrer">Open Gmail Trash</a>
          )}

          <div className="toolbar-divider"></div>

          <span className="toolbar-folder-badge">
            {folderTitle}
          </span>
        </div>

        <div className="toolbar-right-pagination">
          {onLoadMore && <button type="button" onClick={onLoadMore}>Load more</button>}
          <span className="pagination-text">
            {filteredEmails.length === 0
              ? '0 messages'
              : ` ${filteredEmails.length} shown / ${emails.length} loaded`}
          </span>
        </div>
      </div>

      {/* Optional Gmail Category Tabs for Inbox */}
      {folderName === 'inbox' && (
        <div className="gmail-category-tabs">
          <button
            className={`category-tab ${activeTab === 'primary' ? 'active' : ''}`}
            onClick={() => setActiveTab('primary')}
          >
            <span className="tab-icon">📥</span>
            <span className="tab-label">Primary</span>
            {emails.length > 0 && <span className="tab-count">{emails.length}</span>}
          </button>
          <button
            className={`category-tab ${activeTab === 'social' ? 'active' : ''}`}
            onClick={() => setActiveTab('social')}
          >
            <span className="tab-icon">👥</span>
            <span className="tab-label">Social</span>
          </button>
          <button
            className={`category-tab ${activeTab === 'promotions' ? 'active' : ''}`}
            onClick={() => setActiveTab('promotions')}
          >
            <span className="tab-icon">🏷️</span>
            <span className="tab-label">Promotions</span>
          </button>
        </div>
      )}

      {/* Email Rows List */}
      <div className="gmail-email-list">
        {isLoading && emails.length === 0 ? (
          <div className="skeleton-container">
            {[1, 2, 3, 4, 5, 6, 7].map((i) => (
              <div key={i} className="skeleton-email-row">
                <div className="skeleton-box skeleton-chk" />
                <div className="skeleton-box skeleton-sender" />
                <div className="skeleton-box skeleton-subject" />
                <div className="skeleton-box skeleton-date" />
              </div>
            ))}
          </div>
        ) : filteredEmails.length === 0 ? (
          <div className="inbox-empty-state">
            <span className="empty-state-icon">📭</span>
            <h4>No messages in {folderTitle}</h4>
            <p>Your {folderName} folder is empty or no messages match "{searchTerm}".</p>
          </div>
        ) : (
          filteredEmails.map((email) => {
            const isSelected = selectedIds.has(email.id);
            const isStarred = starredIds.has(email.id);
            const snippet = cleanSnippet(email);
            const senderName = formatSender(email.sender);
            const dateTimeDisplay = formatEmailDateTime(email.date);

            return (
              <div
                key={email.id}
                className={`gmail-email-row ${isSelected ? 'row-selected' : ''}`}
                onClick={() => onSelectEmail(email)}
                role="button"
                tabIndex={0}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') onSelectEmail(email);
                }}
              >
                {/* 1. Left Controls: Checkbox & Star */}
                <div className="row-controls" onClick={(e) => e.stopPropagation()}>
                  <input
                    type="checkbox"
                    className="gmail-checkbox"
                    checked={isSelected}
                    onChange={(e) => toggleSelectOne(e, email.id)}
                  />
                  <button
                    className={`star-btn ${isStarred ? 'starred' : ''}`}
                    onClick={(e) => toggleStar(e, email.id)}
                    title={isStarred ? 'Starred' : 'Not starred'}
                    type="button"
                  >
                    {isStarred ? '★' : '☆'}
                  </button>
                </div>

                {/* 2. Sender Name */}
                <div className="row-sender" title={email.sender}>
                  {senderName}
                </div>

                {/* 3. Subject & Snippet Inline */}
                <div className="row-content">
                  <span className="row-subject">
                    {email.subject || '(No Subject)'}
                  </span>
                  <span className="row-snippet-separator">—</span>
                  <span className="row-snippet">
                    {snippet}
                  </span>
                </div>

                {/* 4. Actions & Date Aligned to Far Right */}
                <div className="row-right-group">
                  {folderName === 'trash' && (
                    <>
                      <button
                        type="button"
                        className="row-restore-btn"
                        onClick={(e) => {
                          e.stopPropagation();
                          onRestoreEmail && onRestoreEmail([email.id]);
                        }}
                        title="Restore to Inbox"
                      >
                        ♻️
                      </button>
                      {email.db_id != null && (
                      <button
                        type="button"
                        className="row-perm-delete-btn"
                        onClick={(e) => {
                          e.stopPropagation();
                          setConfirmDialog({
                            title: 'Delete Email Permanently?',
                            message: `Are you sure you want to permanently delete "${email.subject || '(No Subject)'}"? This action cannot be undone.`,
                            onConfirm: () => {
                              onDeletePermanently && onDeletePermanently([email.id]);
                              setConfirmDialog(null);
                            }
                          });
                        }}
                        title="Delete Permanently"
                      >
                        ❌
                      </button>
                      )}
                    </>
                  )}
                  <div className="row-datetime">
                    {dateTimeDisplay}
                  </div>
                </div>
              </div>
            );
          })
        )}
      </div>

      {/* Confirmation Modal for Permanent Deletion */}
      {confirmDialog && (
        <div className="modal-overlay" onClick={() => setConfirmDialog(null)}>
          <div className="confirm-perm-modal" onClick={(e) => e.stopPropagation()}>
            <div className="confirm-perm-header">
              <span className="confirm-perm-icon">⚠️</span>
              <h3>{confirmDialog.title}</h3>
            </div>
            <div className="confirm-perm-body">
              <p>{confirmDialog.message}</p>
            </div>
            <div className="confirm-perm-footer">
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setConfirmDialog(null)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn-danger-confirm"
                onClick={confirmDialog.onConfirm}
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
