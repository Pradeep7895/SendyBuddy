import React from 'react';
import { deleteLocalHistory } from '../services/api';

export default function Sidebar({
  activeFolder,
  onSelectFolder,
  folderCounts,
  meetingCount,
  authStatus,
  onConnectGoogle,
  activeView,
  onSelectView,
  onComposeClick,
  userProfile,
  onPrivacy,
  onLogout
}) {
  const [deletingHistory, setDeletingHistory] = React.useState(false);
  const [historyError, setHistoryError] = React.useState('');
  const clearHistory = async () => {
    if (!window.confirm('Delete this account’s locally stored email copies and AI analysis? Gmail originals, calendar events and tasks remain. You will be signed out. Minimal duplicate-operation records are retained.')) return;
    setDeletingHistory(true);
    setHistoryError('');
    try {
      await deleteLocalHistory();
      window.location.reload();
    } catch (error) {
      setHistoryError(error.message);
      setDeletingHistory(false);
    }
  };
  const folders = [
    { id: 'inbox', label: 'Inbox', icon: '📥' },
    { id: 'sent', label: 'Sent', icon: '📤' },
    { id: 'drafts', label: 'Drafts', icon: '📝' },
    { id: 'spam', label: 'Spam', icon: '⚠️' },
    { id: 'trash', label: 'Trash', icon: '🗑️' },
  ];

  return (
    <aside className="sidebar">
      <div className="sidebar-brand">
        <div className="brand-icon">
          <span>✨</span>
        </div>
        <div className="brand-text">
          <h2>SendyBuddy</h2>
          <span className="brand-sub">Executive Suite</span>
        </div>
      </div>

      <div className="sidebar-compose-section">
        <button
          className="btn-gmail-compose"
          onClick={onComposeClick}
          title="Compose new email with AI Assistant"
        >
          <span className="compose-plus-icon">+</span>
          <span className="compose-label">Compose</span>
        </button>
      </div>

      <nav className="sidebar-nav">
        <ul className="folder-list">
          <li><button className={`folder-item ${activeView === 'delivery' ? 'active' : ''}`} onClick={() => onSelectView('delivery')}>
            <span className="folder-label">Delivery status</span>
          </button></li>
          {/* Inbox */}
          <li>
            <button
              className={`folder-item ${activeView === 'emails' && activeFolder === 'inbox' ? 'active' : ''}`}
              onClick={() => {
                onSelectView('emails');
                onSelectFolder('inbox');
              }}
            >
              <span className="folder-icon">📥</span>
              <span className="folder-label">Inbox</span>
              {folderCounts.inbox > 0 && <span className="folder-badge">{folderCounts.inbox}</span>}
            </button>
          </li>

          {/* Sent */}
          <li>
            <button
              className={`folder-item ${activeView === 'emails' && activeFolder === 'sent' ? 'active' : ''}`}
              onClick={() => {
                onSelectView('emails');
                onSelectFolder('sent');
              }}
            >
              <span className="folder-icon">📤</span>
              <span className="folder-label">Sent</span>
              {folderCounts.sent > 0 && <span className="folder-badge">{folderCounts.sent}</span>}
            </button>
          </li>

          {/* Scheduled Meetings */}
          <li>
            <button
              className={`folder-item ${activeView === 'meetings' ? 'active' : ''}`}
              onClick={() => onSelectView('meetings')}
            >
              <span className="folder-icon">📅</span>
              <span className="folder-label">Scheduled Meetings</span>
              {meetingCount != null && <span className="folder-badge badge-alt">{meetingCount}</span>}
            </button>
          </li>

          {/* Tasks */}
          <li>
            <button
              className={`folder-item ${activeView === 'tasks' ? 'active' : ''}`}
              onClick={() => onSelectView('tasks')}
            >
              <span className="folder-icon">✅</span>
              <span className="folder-label">Tasks</span>
              {folderCounts.tasks > 0 && (
                <span className="folder-badge">{folderCounts.tasks}</span>
              )}
            </button>
          </li>

          {/* Spam */}
          <li>
            <button
              className={`folder-item ${activeView === 'emails' && activeFolder === 'spam' ? 'active' : ''}`}
              onClick={() => {
                onSelectView('emails');
                onSelectFolder('spam');
              }}
            >
              <span className="folder-icon">⚠️</span>
              <span className="folder-label">Spam</span>
              {folderCounts.spam > 0 && <span className="folder-badge">{folderCounts.spam}</span>}
            </button>
          </li>

          {/* Trash */}
          <li>
            <button
              className={`folder-item ${activeView === 'emails' && activeFolder === 'trash' ? 'active' : ''}`}
              onClick={() => {
                onSelectView('emails');
                onSelectFolder('trash');
              }}
            >
              <span className="folder-icon">🗑️</span>
              <span className="folder-label">Trash</span>
              {folderCounts.trash > 0 && <span className="folder-badge">{folderCounts.trash}</span>}
            </button>
          </li>
        </ul>
      </nav>

      <div className="sidebar-footer">
        <p>Local email and AI history expires after 30 days.</p>
        <button type="button" className="privacy-button" disabled={deletingHistory} onClick={clearHistory}>
          {deletingHistory ? 'Deleting local history…' : 'Delete local history'}
        </button>
        {historyError && <p role="alert">{historyError}</p>}
        <button className="privacy-button" type="button" onClick={onPrivacy}>Hide workspace</button>
        <div className="sidebar-profile-card">
          <div className="profile-section-title">Profile</div>

          <div className="profile-user-row">
            <div className="profile-avatar-wrapper">
              {userProfile?.avatar && (
                <img
                  src={userProfile.avatar}
                  alt={userProfile.name || 'User'}
                  className="profile-avatar-img"
                  onError={(e) => {
                    e.target.style.display = 'none';
                    const fallback = e.target.parentElement.querySelector('.profile-avatar-fallback');
                    if (fallback) fallback.style.display = 'flex';
                  }}
                />
              )}
              <div
                className="profile-avatar-fallback"
                style={{ display: userProfile?.avatar ? 'none' : 'flex' }}
              >
                {userProfile?.initials || 'U'}
              </div>
            </div>

            <div className="profile-details-col">
              <span className="profile-display-name" title={userProfile?.name}>
                {userProfile?.name || 'Google User'}
              </span>
              <span className="profile-email-address" title={userProfile?.email}>
                {userProfile?.email || ''}
              </span>
            </div>
          </div>

          <div className="profile-status-row">
            <span className="profile-status-dot connected"></span>
            <span className="profile-status-text">Connected</span>
          </div>

          <button
            type="button"
            className="btn-sidebar-logout"
            onClick={onLogout}
            title="Log out of Google account"
          >
            <span>Logout</span>
          </button>
        </div>
      </div>
    </aside>
  );
}

