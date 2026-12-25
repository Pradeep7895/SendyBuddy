import { authorizeGoogle } from '../security.js';
import React, { useState, useEffect } from 'react';
import { getAuthUrl } from '../services/api';

const AUTH_ERRORS = {
  invalid_state: 'The login request expired or was invalid. Please try again.',
  cancelled: 'Google sign-in was cancelled.',
  unauthorized: 'This Google account is not authorized for SendyBuddy.',
  permissions: 'The permissions returned by Google differ from those requested. Review your consent choices. If you previously connected this app, remove its old Google Account connection and sign in again.',
  failed: 'Google sign-in could not be completed. Please try again.'
};

export default function LoginPage({ showToast }) {
  const [isAuthenticating, setIsAuthenticating] = useState(false);
  const [authError, setAuthError] = useState(() => {
    const code = new URLSearchParams(window.location.search).get('auth_error');
    return code ? AUTH_ERRORS[code] || AUTH_ERRORS.failed : null;
  });

  useEffect(() => {
    const url = new URL(window.location.href);
    if (url.searchParams.has('auth_error')) {
      url.searchParams.delete('auth_error');
      window.history.replaceState({}, '', url);
    }
  }, []);

  const handleGoogleLogin = async () => {
    setIsAuthenticating(true);
    setAuthError(null);
    try {
      const result = await getAuthUrl();
      if (!result.authorization_url) {
        throw new Error('Google authorization URL was not generated.');
      }
      authorizeGoogle(result.authorization_url);
    } catch (err) {
      setIsAuthenticating(false);
      setAuthError(err.message || 'Failed to initialize Google Sign-In.');
      showToast?.(`Google Login Failed: ${err.message}`, 'error');
    }
  };

  return (
    <div className="login-page-container">
      <div className="login-bg-decorations">
        <div className="bg-glow glow-1"></div>
        <div className="bg-glow glow-2"></div>
      </div>

      <div className="login-card-wrapper">
        <div className="login-card">
          {/* Brand Header */}
          <div className="login-brand-header">
            <div className="login-brand-logo">
              <span className="logo-sparkle">✨</span>
            </div>
            <h1 className="login-app-name">SendyBuddy</h1>
            <span className="login-app-badge">Executive Workspace</span>
          </div>

          {/* Description */}
          <p className="login-description">
            Manage Gmail, Calendar, AI Email Drafting, and Email Analysis from a single workspace.
          </p>

          {/* Error Banner */}
          {authError && (
            <div className="login-error-banner">
              <span className="error-icon">⚠️</span>
              <span className="error-text">{authError}</span>
            </div>
          )}

          {/* Primary Action Button: Continue with Google */}
          <div className="login-actions-container">
            <button
              type="button"
              className="btn-google-signin"
              onClick={handleGoogleLogin}
              disabled={isAuthenticating}
            >
              {isAuthenticating ? (
                <>
                  <span className="login-spinner"></span>
                  <span>Connecting to Google...</span>
                </>
              ) : (
                <>
                  <svg className="google-icon" viewBox="0 0 24 24" width="22" height="22">
                    <path
                      fill="#4285F4"
                      d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.8-2.4 3.65v3.05h3.9c2.28-2.1 3.645-5.2 3.645-9.14z"
                    />
                    <path
                      fill="#34A853"
                      d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.9-3.05c-1.08.72-2.45 1.16-4.03 1.16-3.1 0-5.74-2.09-6.68-4.91H1.26v3.15C3.25 21.36 7.31 24 12 24z"
                    />
                    <path
                      fill="#FBBC05"
                      d="M5.32 14.29c-.24-.72-.38-1.49-.38-2.29s.14-1.57.38-2.29V6.56H1.26C.46 8.15 0 9.99 0 12s.46 3.85 1.26 5.44l4.06-3.15z"
                    />
                    <path
                      fill="#EA4335"
                      d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.25 2.64 1.26 6.56l4.06 3.15c.94-2.82 3.58-4.96 6.68-4.96z"
                    />
                  </svg>
                  <span className="btn-text">Continue with Google</span>
                </>
              )}
            </button>
          </div>

          {/* Account Notice */}
          <div className="login-notice-section">
            <p className="login-notice-text">
              Only Gmail and Google Workspace accounts are supported.
            </p>
          </div>

          <div className="login-divider"></div>

          {/* Features Highlights */}
          <div className="login-features-grid">
            <div className="login-feature-item">
              <span className="feature-icon">⚡</span>
              <div className="feature-info">
                <strong>AI Copilot</strong>
                <span>Contextual drafting & smart replies</span>
              </div>
            </div>
            <div className="login-feature-item">
              <span className="feature-icon">📅</span>
              <div className="feature-info">
                <strong>Calendar Sync</strong>
                <span>Free/busy detection & scheduling</span>
              </div>
            </div>
            <div className="login-feature-item">
              <span className="feature-icon">✅</span>
              <div className="feature-info">
                <strong>Task Extraction</strong>
                <span>Review and approve action items</span>
              </div>
            </div>
            <div className="login-feature-item">
              <span className="feature-icon">🔒</span>
              <div className="feature-info">
                <strong>Google OAuth 2.0</strong>
                <span>Secure browser sessions</span>
              </div>
            </div>
          </div>

          {/* Footer security badge */}
          <div className="login-footer-security">
            <span className="security-icon">🛡️</span>
            <span>Enterprise Google-Only Authentication • SendyBuddy v1.0</span>
          </div>
        </div>
      </div>
    </div>
  );
}

