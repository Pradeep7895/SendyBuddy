import { AccountEmail } from './ReviewNotice';
import { useIdleGuard } from './useIdleGuard';
import { authorizeGoogle } from './security.js';
import React, { useState, useEffect, useRef } from 'react';
import Sidebar from './components/Sidebar';
import EmailList from './components/EmailList';
import EmailDetail from './components/EmailDetail';
import ScheduledMeetings from './components/ScheduledMeetings';
import TasksView from './components/TasksView';
import ComposeModal from './components/ComposeModal';
import Toast from './components/Toast';
import LoginPage from './components/LoginPage';
import {
  fetchEmails,
  fetchEmailDetail,
  fetchFolderCounts,
  processEmail,
  reviewAIAction,
  getAuthStatus,
  getAuthUrl,
  getUserProfile,
  logoutUser,
  clearClientSession,
  SESSION_MARKER_KEY,
  fetchTasks,
  fetchScheduledMeetings,
  moveToTrash,
  restoreEmail,
  deletePermanently
} from './services/api';
import './App.css';

export default function App() {
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [isAuthChecking, setIsAuthChecking] = useState(true);
  const [userProfile, setUserProfile] = useState(null);
  const [meetings, setMeetings] = useState(null);
  const [calendarError, setCalendarError] = useState(false);
  const [calendarRevision, setCalendarRevision] = useState(0);
  const refreshCalendar = () => setCalendarRevision(value => value + 1);

  useEffect(() => {
    if (!isAuthenticated) return;
    let active = true;
    setMeetings(null);
    setCalendarError(false);
    fetchScheduledMeetings(30).then(data => {
      if (active) setMeetings(data.meetings);
    }).catch(() => {
      if (active) setCalendarError(true);
    });
    return () => { active = false; };
  }, [isAuthenticated, calendarRevision]);

  const [activeFolder, setActiveFolder] = useState('inbox');
  const [activeView, setActiveView] = useState('emails'); // 'emails' | 'meetings' | 'tasks'
  const [nextCursor, setNextCursor] = useState(null);
  const [emails, setEmails] = useState([]);
  const [folderCache, setFolderCache] = useState({}); // { inbox: [...], sent: [...], etc. }
  const [selectedEmail, setSelectedEmail] = useState(null);
  const [analysisResults, setAnalysisResults] = useState({}); // email_id -> result
  const [isEmailLoading, setIsEmailLoading] = useState(false);
  const [isBackgroundFetching, setIsBackgroundFetching] = useState(false);
  const [isProcessing, setIsProcessing] = useState(false);
  const [isComposeOpen, setIsComposeOpen] = useState(false);

  const activeRequestIdRef = useRef(0);
  const folderCacheRef = useRef({});
  folderCacheRef.current = folderCache;

  const [folderCounts, setFolderCounts] = useState({
    inbox: 0,
    sent: 0,
    drafts: 0,
    spam: 0,
    trash: 0,
    tasks: 0
  });

  const [authStatus, setAuthStatus] = useState({
    gmail_authenticated: false,
    calendar_authenticated: false,
    database_connected: false,
    database_fallback: false,
    ai_engine_configured: false,
    ai_engine_model: 'gpt-4o-mini'
  });

  const [toasts, setToasts] = useState([]);

  const showToast = (message, type = 'info') => {
    const id = Date.now() + Math.random();
    setToasts((prev) => [...prev, { id, message, type }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 4500);
  };

  const dismissToast = (id) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  };

  // Sync folder counts across all mailboxes from database & service
  const refreshFolderCounts = async () => {
    try {
      const data = await fetchFolderCounts();
      if (data && data.counts) {
        setFolderCounts((prev) => ({
          ...prev,
          ...data.counts
        }));
      }
    } catch (e) {
      console.warn('Could not fetch folder counts');
    }
  };

  // Load system status, task count, and folder counts
  const loadSystemStatus = async () => {
    try {
      const status = await getAuthStatus();
      setAuthStatus(status);
    } catch (e) {
      console.warn('Could not fetch auth status');
    }

    try {
      const taskData = await fetchTasks();
      setFolderCounts((prev) => ({ ...prev, tasks: (taskData.tasks || []).length }));
    } catch (e) {
      console.warn('Could not fetch task count');
    }

    await refreshFolderCounts();
  };

  // Load emails for folder with SWR (Stale-While-Revalidate) caching
  const loadFolderEmails = async (folder, forceRefresh = false, cursor = null) => {
    if (!cursor) setNextCursor(null);
    const reqId = ++activeRequestIdRef.current;
    const cached = folderCacheRef.current[folder];

    if (cached && !forceRefresh && !cursor) {
      // Instant 0ms render from memory!
      setEmails(cached);
      setIsEmailLoading(false);
      setIsBackgroundFetching(true);
    } else {
      if (!cached) {
        setEmails([]);
        setIsEmailLoading(true);
      } else {
        setIsBackgroundFetching(true);
      }
    }

    try {
      const data = await fetchEmails(folder, forceRefresh, cursor);
      if (reqId === activeRequestIdRef.current) {
        const batch = data.emails || [];
        const fetched = cursor
          ? Array.from(new Map([...(cached || []), ...batch].map(item => [item.id, item])).values())
          : batch;
        setNextCursor(data.next_cursor || null);
        setFolderCache((prev) => ({ ...prev, [folder]: fetched }));
        setEmails(fetched);
      }
    } catch (err) {
      if (reqId === activeRequestIdRef.current) {
        if (!cached || cursor) {
          showToast(`Error fetching ${folder}: ${err.message}`, 'error');
        }
      }
    } finally {
      if (reqId === activeRequestIdRef.current) {
        setIsEmailLoading(false);
        setIsBackgroundFetching(false);
      }
    }
  };

  const resetAuthentication = () => {
    clearClientSession();
    activeRequestIdRef.current += 1;
    folderCacheRef.current = {};
    setNextCursor(null);
    setIsAuthenticated(false);
    setUserProfile(null);
    setMeetings(null);
    setEmails([]);
    setFolderCache({});
    setSelectedEmail(null);
    setAnalysisResults({});
    setFolderCounts({ inbox: 0, sent: 0, drafts: 0, spam: 0, trash: 0, tasks: 0 });
    setIsEmailLoading(false);
    setIsBackgroundFetching(false);
    setIsProcessing(false);
    setIsComposeOpen(false);
    setActiveFolder('inbox');
    setActiveView('emails');
    setAuthStatus({
      gmail_authenticated: false,
      calendar_authenticated: false,
      database_connected: false,
      database_fallback: false,
      ai_engine_configured: false,
      ai_engine_model: ''
    });
  };

  useEffect(() => {
    const handleSessionExpired = () => {
      resetAuthentication();
      showToast('Your session has expired. Please sign in again.', 'warning');
    };
    window.addEventListener('sendybuddy:session-expired', handleSessionExpired);
    return () => window.removeEventListener('sendybuddy:session-expired', handleSessionExpired);
  }, []);

  const warning = useIdleGuard(userProfile);
  const [privateMode, setPrivateMode] = useState(() => {
    try { return sessionStorage.getItem('privacy') === 'on'; } catch { return false; }
  });
  function privacy(enabled) {
    setPrivateMode(enabled);
    try { sessionStorage.setItem('privacy', enabled ? 'on' : 'off'); } catch { /* tab only */ }
  }

  useEffect(() => {
    if (!isAuthenticated || !userProfile?.session_marker) return;
    const handleAccountChange = (event) => {
      if (event.key === SESSION_MARKER_KEY && event.newValue !== userProfile.session_marker) {
        resetAuthentication();
        showToast('The browser session changed. Please sign in again.', 'warning');
      }
    };
    window.addEventListener('storage', handleAccountChange);
    return () => window.removeEventListener('storage', handleAccountChange);
  }, [isAuthenticated, userProfile]);

  // A verified application session is required before the dashboard loads.
  useEffect(() => {
    const checkAuthAndInit = async () => {
      try {
        const status = await getAuthStatus();
        if (status.authenticated) {
          const profile = await getUserProfile();
          if (profile.authenticated) {
            setAuthStatus(status);
            setUserProfile(profile);
            setIsAuthenticated(true);
            await loadSystemStatus();
            await loadFolderEmails('inbox', false);
          }
        }
      } catch (err) {
        resetAuthentication();
        console.warn('Authentication check failed:');
      } finally {
        setIsAuthChecking(false);
      }
    };
    checkAuthAndInit();
  }, []);

  const handleLogout = async () => {
    try {
      await logoutUser();
      resetAuthentication();
      showToast('Logged out of Google successfully.', 'info');
    } catch (err) {
      showToast(`Logout failed: ${err.message}`, 'error');
    }
  };

  const handleSelectFolder = (folder) => {
    if (folder === activeFolder && activeView === 'emails' && !selectedEmail) {
      return;
    }
    setActiveFolder(folder);
    setSelectedEmail(null);
    if (activeView !== 'emails') {
      setActiveView('emails');
    }
    loadFolderEmails(folder, false);
  };

  const handleSelectView = (view) => {
    if (view === 'meetings') refreshCalendar();
    setActiveView(view);
    setSelectedEmail(null);
  };

  const handleSelectEmail = async (email) => {
    setSelectedEmail(email); // Instantly display with available summary/snippet
    try {
      const detailRes = await fetchEmailDetail(email.id);
      if (detailRes && detailRes.email) {
        setSelectedEmail((prev) => (prev && prev.id === email.id ? { ...prev, ...detailRes.email } : prev));
        // Cache full body in folderCache
        setFolderCache((prev) => {
          const currentList = prev[activeFolder] || [];
          return {
            ...prev,
            [activeFolder]: currentList.map((e) => (e.id === email.id ? { ...e, ...detailRes.email } : e))
          };
        });
      }
    } catch (err) {
      console.warn("Could not fetch full email body:");
    }
  };

  const handleEmailSent = async () => {
    // Local send receipts use db-* IDs. Only Gmail supplies mailbox row IDs.
    setFolderCache((prev) => {
      const next = { ...prev };
      delete next.sent;
      return next;
    });
    await Promise.all([loadFolderEmails(activeFolder, true), loadSystemStatus()]);
  };

  const handleProcessEmail = async (email) => {
    setIsProcessing(true);
    try {
      const result = await processEmail(email);
      setAnalysisResults((prev) => ({
        ...prev,
        [email.id]: result
      }));
      showToast('AI analysis complete. Review each proposed action before approving it.', 'success');
      return result;
    } catch (err) {
      showToast(`AI Processing Failed: ${err.message}`, 'error');
      throw err;
    } finally {
      setIsProcessing(false);
    }
  };

  const handleActionDecision = async (emailId, actionId, decision) => {
    try {
      const updated = await reviewAIAction(actionId, decision);
      setAnalysisResults((prev) => {
        const analysis = prev[emailId];
        if (!analysis) return prev;
        return {
          ...prev,
          [emailId]: {
            ...analysis,
            actions: {
              ...analysis.actions,
              proposals: analysis.actions.proposals.map((proposal) => proposal.id === updated.id ? updated : proposal)
            }
          }
        };
      });
      if (updated.status === 'executed') {
        showToast(updated.kind === 'meeting' ? 'Approved meeting booked.' : 'Approved task created.', 'success');
        await loadSystemStatus();
      } else if (updated.error) {
        showToast(updated.error, 'error');
      } else if (updated.status === 'expired') {
        showToast('This proposal expired. Re-analyze the email to review fresh proposals.', 'warning');
      }
    } catch (err) {
      showToast(`Action review failed: ${err.message}`, 'error');
    }
  };

  const handleConnectGoogle = async () => {
    try {
      const res = await getAuthUrl();
      if (res.authorization_url) {
        authorizeGoogle(res.authorization_url);
      }
    } catch (err) {
      showToast(`Cannot launch OAuth: ${err.message}`, 'error');
    }
  };

  const handleMoveToTrash = async (emailIds) => {
    const ids = Array.isArray(emailIds) ? emailIds : [emailIds];
    if (ids.length === 0) return;

    const idSet = new Set(ids);

    // Optimistically remove from current list and update cache
    setEmails((prev) => prev.filter((e) => !idSet.has(e.id)));
    setFolderCache((prev) => {
      const currentList = prev[activeFolder] || [];
      const updatedList = currentList.filter((e) => !idSet.has(e.id));
      const removedItems = currentList.filter((e) => idSet.has(e.id)).map((e) => ({ ...e, folder: 'trash' }));
      const trashList = prev.trash || [];
      return {
        ...prev,
        [activeFolder]: updatedList,
        trash: [...removedItems, ...trashList.filter((e) => !idSet.has(e.id))]
      };
    });

    // Update counts optimistically
    setFolderCounts((prev) => ({
      ...prev,
      [activeFolder]: Math.max(0, (prev[activeFolder] || 0) - ids.length),
      trash: (prev.trash || 0) + ids.length
    }));

    // If currently reading one of the trashed emails, return to list view
    if (selectedEmail && idSet.has(selectedEmail.id)) {
      setSelectedEmail(null);
    }

    try {
      await moveToTrash(ids);
      const msg = ids.length === 1 ? 'Email moved to Trash.' : `${ids.length} emails moved to Trash.`;
      showToast(msg, 'success');
    } catch (err) {
      setFolderCache({});
      showToast(`Failed to move to Trash: ${err.message}`, 'error');
      loadFolderEmails(activeFolder, true);
    } finally {
      refreshFolderCounts();
    }
  };

  const handleRestoreEmail = async (emailIds, targetFolder = 'inbox') => {
    const ids = Array.isArray(emailIds) ? emailIds : [emailIds];
    if (ids.length === 0) return;

    const idSet = new Set(ids);

    // Optimistically update lists and cache
    setEmails((prev) => prev.filter((e) => !idSet.has(e.id)));
    setFolderCache((prev) => {
      const trashList = prev.trash || [];
      const restoredItems = trashList
        .filter((e) => idSet.has(e.id))
        .map((e) => ({ ...e, folder: e.sender === 'me' ? 'sent' : targetFolder }));
      const remainingTrash = trashList.filter((e) => !idSet.has(e.id));
      const targetList = prev[targetFolder] || [];
      return {
        ...prev,
        trash: remainingTrash,
        [targetFolder]: [...restoredItems, ...targetList.filter((e) => !idSet.has(e.id))]
      };
    });

    // Optimistically update counts
    setFolderCounts((prev) => ({
      ...prev,
      trash: Math.max(0, (prev.trash || 0) - ids.length),
      [targetFolder]: (prev[targetFolder] || 0) + ids.length
    }));

    if (selectedEmail && idSet.has(selectedEmail.id)) {
      setSelectedEmail(null);
    }

    try {
      await restoreEmail(ids, targetFolder);
      const msg = ids.length === 1 ? 'Email restored to Inbox.' : `${ids.length} emails restored to Inbox.`;
      showToast(msg, 'success');
    } catch (err) {
      setFolderCache({});
      showToast(`Failed to restore email: ${err.message}`, 'error');
      loadFolderEmails('trash', true);
    } finally {
      refreshFolderCounts();
    }
  };

  const handleDeletePermanently = async (emailIds) => {
    const ids = Array.isArray(emailIds) ? emailIds : [emailIds];
    if (ids.length === 0) return;

    const idSet = new Set(ids);

    // Optimistically remove from trash
    setEmails((prev) => prev.filter((e) => !idSet.has(e.id)));
    setFolderCache((prev) => {
      const trashList = prev.trash || [];
      return {
        ...prev,
        trash: trashList.filter((e) => !idSet.has(e.id))
      };
    });

    setFolderCounts((prev) => ({
      ...prev,
      trash: Math.max(0, (prev.trash || 0) - ids.length)
    }));

    if (selectedEmail && idSet.has(selectedEmail.id)) {
      setSelectedEmail(null);
    }

    try {
      await deletePermanently(ids);
      const msg = ids.length === 1 ? 'Email permanently deleted.' : `${ids.length} emails permanently deleted.`;
      showToast(msg, 'success');
    } catch (err) {
      setFolderCache({});
      showToast(`Failed to delete email: ${err.message}`, 'error');
      loadFolderEmails('trash', true);
    } finally {
      refreshFolderCounts();
    }
  };

  if (isAuthChecking) {
    return (
      <div className="auth-splash-screen">
        <div className="auth-splash-card">
          <div className="auth-splash-logo">✨</div>
          <h2 className="auth-splash-title">SendyBuddy</h2>
          <p className="auth-splash-sub">Verifying Google authentication session...</p>
          <div className="auth-splash-spinner"></div>
        </div>
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <div className="app-container">
        <Toast toasts={toasts} onDismiss={dismissToast} />
        <LoginPage
          showToast={showToast}
        />
      </div>
    );
  }

  return (
    <AccountEmail.Provider value={userProfile?.email}>
    {warning && <div role="alert" className="session-warning">{warning}</div>}
    {privateMode && <div className="privacy-curtain">
      <h2>Workspace hidden</h2>
      <p>Stop sharing your screen before showing messages.</p>
      <button type="button" onClick={() => privacy(false)}>Show workspace</button>
    </div>}
    <div className="app-container" style={privateMode ? { display: 'none' } : undefined}>
      <Toast toasts={toasts} onDismiss={dismissToast} />

      {/* 1. Left Column: Sidebar */}
      <Sidebar
        meetingCount={meetings?.length}
        activeFolder={activeFolder}
        onSelectFolder={handleSelectFolder}
        folderCounts={folderCounts}
        authStatus={authStatus}
        onConnectGoogle={handleConnectGoogle}
        activeView={activeView}
        onSelectView={handleSelectView}
        onComposeClick={() => setIsComposeOpen(true)}
        userProfile={userProfile}
        onPrivacy={() => privacy(true)}
        onLogout={handleLogout}
      />

      {/* Main Working View (Gmail workflow: Email List OR Full-screen Email Detail) */}
      {activeView === 'emails' && (
        !selectedEmail ? (
          <EmailList
            emails={emails}
            onSelectEmail={handleSelectEmail}
            isLoading={isEmailLoading}
            isBackgroundFetching={isBackgroundFetching}
            onLoadMore={nextCursor && !isBackgroundFetching ? () => loadFolderEmails(activeFolder, false, nextCursor) : null}
            onRefresh={() => Promise.all([loadFolderEmails(activeFolder, true), refreshFolderCounts()])}
            folderName={activeFolder}
            onMoveToTrash={handleMoveToTrash}
            onRestoreEmail={handleRestoreEmail}
            onDeletePermanently={handleDeletePermanently}
          />
        ) : (
          <EmailDetail
            email={selectedEmail}
            onBack={() => setSelectedEmail(null)}
            folderName={activeFolder}
            onProcessEmail={handleProcessEmail}
            onActionDecision={handleActionDecision}
            isProcessing={isProcessing}
            analysisResult={analysisResults[selectedEmail.id]}
            onReplyClick={() => setIsComposeOpen(true)}
            onEmailSent={handleEmailSent}
            showToast={showToast}
            onMoveToTrash={handleMoveToTrash}
            onRestoreEmail={handleRestoreEmail}
            onDeletePermanently={handleDeletePermanently}
          />
        )
      )}

      {activeView === 'meetings' && (
        <ScheduledMeetings meetings={meetings} error={calendarError} loadMeetings={refreshCalendar} />
      )}

      {activeView === 'tasks' && (
        <TasksView showToast={showToast} />
      )}


      {/* Compose Modal Dialog (Prompt 17) */}
      <ComposeModal
        isOpen={isComposeOpen}
        onClose={() => setIsComposeOpen(false)}
        onEmailSent={handleEmailSent}
        showToast={showToast}
      />
    </div>
    </AccountEmail.Provider>
  );
}

