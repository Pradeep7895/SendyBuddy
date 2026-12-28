import ReviewNotice from '../ReviewNotice';
import { calendarLink } from '../security.js';
import React, { useState } from 'react';

export default function AnalysisCards({ analysisResult, onOpenReply, onActionDecision }) {
  const [reviewing, setReviewing] = useState(null);
  const [busy, setBusy] = useState(null);

  const decide = async (proposal, decision) => {
    if (busy) return;
    setBusy(proposal.id);
    try {
      await onActionDecision(proposal.id, decision);
    } finally {
      setBusy(null);
      setReviewing(null);
    }
  };
  if (!analysisResult) {
    return (
      <div className="analysis-empty-placeholder">
        <span className="placeholder-icon">🤖</span>
        <h4>AI Executive Analysis Pending</h4>
        <p>Click <strong>"Process with AI"</strong> above to extract entities, prepare tasks and meeting proposals, and draft a reply for your review.</p>
      </div>
    );
  }

  const { analysis, entities, actions, clarifications } = analysisResult;

  return (
    <div className="analysis-cards-grid">
      {/* 1. CLASSIFICATION CARD */}
      <div className="card-ai card-classification">
        <div className="card-ai-header">
          <div className="card-header-left">
            <span className="card-header-icon">✨</span>
            <span className="card-title-text">CLASSIFICATION</span>
          </div>
          <div className="card-badges-right">
            <span className={`badge-pill badge-urgency-${analysis.urgency}`}>
              {analysis.urgency.toUpperCase()} URGENCY
            </span>
            <span className="badge-pill badge-intent">
              {analysis.intent.toUpperCase()}
            </span>
          </div>
        </div>
        <div className="card-ai-body">
          <p className="classification-summary">
            {analysis.reasoning || `Discussion classified as ${analysis.intent.toUpperCase()} with ${Math.round(analysis.confidence * 100)}% AI confidence.`}
          </p>
        </div>
      </div>

      {/* 2. EXTRACTED ENTITIES CARD */}
      <div className="card-ai card-entities">
        <div className="card-ai-header">
          <div className="card-header-left">
            <span className="card-header-icon">📅</span>
            <span className="card-title-text">EXTRACTED ENTITIES</span>
          </div>
          <span className="badge-pill badge-duration">
            {entities.duration ? `${entities.duration} mins` : '30 mins'}
          </span>
        </div>
        <div className="card-ai-body">
          <div className="entity-fields-list">
            <div className="entity-field-item">
              <span className="entity-field-label">🕒 PROPOSED TIMES</span>
              <span className="entity-field-value">
                {entities.times && entities.times.length > 0
                  ? entities.times.join(', ')
                  : 'Flexible / During Business Hours'}
              </span>
            </div>

            <div className="entity-field-item">
              <span className="entity-field-label">📍 PLATFORM / LOCATION</span>
              <span className="entity-field-value">
                {entities.location || 'Google Meet'}
              </span>
            </div>

            <div className="entity-field-item">
              <span className="entity-field-label">👥 ATTENDEES</span>
              <span className="entity-field-value">
                {entities.attendees && entities.attendees.length > 0
                  ? entities.attendees.join(', ')
                  : 'N/A'}
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* 3. PROPOSED ACTIONS CARD */}
      <div className="card-ai card-actions">
        <div className="card-ai-header">
          <div className="card-header-left">
            <span className="card-header-icon">?</span>
            <span className="card-title-text">REVIEW ACTIONS</span>
          </div>
        </div>
        <div className="card-ai-body">
          <p className="text-muted">AI analysis prepares proposals. Review each action before approving it.</p>
          {!(actions.proposals || []).length && <p className="text-muted">No actionable proposals were found.</p>}
          {(actions.proposals || []).map((proposal) => {
            const isMeeting = proposal.kind === 'meeting';
            const data = proposal.payload;
            const isPending = proposal.status === 'pending';
            return (
              <div className="action-item-block" key={proposal.id}>
                <div className="action-title-row">
                  <span className={`action-tag ${proposal.status === 'executed' ? 'tag-success' : 'tag-info'}`}>
                    {isMeeting ? 'Meeting proposal' : 'Task proposal'}
                  </span>
                  <span className="pending-review-badge">{proposal.status.replaceAll('_', ' ')}</span>
                </div>
                <strong className="proposal-detail">{isMeeting ? data.summary : data.title}</strong>
                {isPending && <ReviewNotice invitation recipients={isMeeting ? data.attendees : []}
                  text={[data.title, data.summary, data.description, data.location].join(' ')} />}
                {isMeeting ? (
                  <dl className="proposal-details">
                    <dt>Starts (UTC)</dt><dd>{new Date(data.start).toLocaleString('en-GB', {timeZone: 'UTC'})}</dd>
                    <dt>Ends (UTC)</dt><dd>{new Date(data.end).toLocaleString('en-GB', {timeZone: 'UTC'})}</dd>
                    <dt>Your timezone</dt><dd>{Intl.DateTimeFormat().resolvedOptions().timeZone}</dd>
                    <dt>Starts (your time)</dt><dd>{new Date(data.start).toLocaleString()}</dd>
                    <dt>Ends (your time)</dt><dd>{new Date(data.end).toLocaleString()}</dd>
                    <dt>Attendees receiving invitations</dt><dd>{data.attendees.join(', ')}</dd>
                    <dt>Location</dt><dd>{data.location}</dd>
                    {data.location.toLowerCase() === 'google meet' && <><dt>Video conference</dt><dd>A Google Meet link will be requested</dd></>}
                  </dl>
                ) : (
                  <dl className="proposal-details">
                    <dt>Description</dt><dd>{data.description || 'No additional details'}</dd>
                    <dt>Assignee</dt><dd>{data.owner || 'Unassigned'}</dd>
                    <dt>Due date</dt><dd>{data.due_date || 'No deadline'}</dd>
                    <dt>Priority</dt><dd>{data.priority}</dd>
                  </dl>
                )}
                {proposal.error && <p className="proposal-error">{proposal.error}</p>}
                {proposal.status === 'executed' && (
                  <p className="text-muted">{isMeeting ? 'Meeting booked and invitations requested.' : 'Task saved to your task list.'}</p>
                )}
                {proposal.status === 'executed' && isMeeting && proposal.result?.htmlLink &&
                  calendarLink(proposal.result.htmlLink) && (
                  <a href={calendarLink(proposal.result.htmlLink)} className="btn-calendar-link" target="_blank" rel="noreferrer">Open in Google Calendar</a>
                )}
                {isPending && onActionDecision && (
                  <>
                    <p className="text-muted">Approval expires {new Date(proposal.expires_at * 1000).toLocaleTimeString()} local time.</p>
                    {reviewing === proposal.id ? (
                      <div className="proposal-confirmation">
                        <p>{isMeeting ? 'Confirm the exact time and recipients above. Google Calendar availability will be checked before invitations are sent.' : 'Confirm that you want to create this task with the details shown above.'}</p>
                        <div className="proposal-controls">
                          <button type="button" className="btn-open-reply-editor" disabled={!!busy}
                            onClick={() => decide(proposal, 'approve')}>
                            {busy === proposal.id ? 'Processing?' : isMeeting ? 'Confirm & send invitations' : 'Confirm & create task'}
                          </button>
                          <button type="button" className="proposal-secondary" disabled={!!busy} onClick={() => setReviewing(null)}>Cancel</button>
                        </div>
                      </div>
                    ) : (
                      <div className="proposal-controls">
                        <button type="button" className="btn-open-reply-editor" disabled={!!busy}
                          onClick={() => setReviewing(proposal.id)}>Review & approve</button>
                        <button type="button" className="proposal-secondary" disabled={!!busy}
                          onClick={() => decide(proposal, 'dismiss')}>Dismiss</button>
                      </div>
                    )}
                  </>
                )}
              </div>
            );
          })}

          {actions.reply && (
            <div className="action-item-block">
              <div className="action-title-row">
                <span className="action-tag tag-reply">Smart reply draft</span>
                <span className="pending-review-badge">Review before sending</span>
              </div>
              <div className="reply-preview-box"><pre>{actions.reply.body}</pre></div>
              {onOpenReply && (
                <div style={{ marginTop: '10px' }}>
                  <button type="button" className="btn-open-reply-editor" onClick={onOpenReply}>
                    Review & Send Reply
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* 4. RED CARD - Clarifications Needed (Supervisor Warnings & Questions) */}
      <div className="card-ai card-red">
        <div className="card-ai-header">
          <span className="card-indicator red-indicator"></span>
          <h4>Supervisor Validation & Clarifications</h4>
          <span className={`card-badge ${clarifications.is_valid ? 'badge-neutral' : 'badge-red'}`}>
            {clarifications.is_valid ? 'VALIDATED' : 'ATTENTION REQUIRED'}
          </span>
        </div>
        <div className="card-ai-body">
          {clarifications.is_valid && clarifications.warnings.length === 0 ? (
            <div className="validation-success-row">
              <span className="val-icon">✓</span>
              <span>The extracted fields passed review checks. Actions still require your approval.</span>
            </div>
          ) : (
            <div className="clarification-content">
              {clarifications.warnings && clarifications.warnings.length > 0 && (
                <div className="warnings-subblock">
                  <span className="warning-label">Warnings Identified:</span>
                  <ul className="warning-list">
                    {clarifications.warnings.map((w, i) => (
                      <li key={i}>{w}</li>
                    ))}
                  </ul>
                </div>
              )}

              {clarifications.questions && clarifications.questions.length > 0 && (
                <div className="questions-subblock">
                  <span className="questions-label">Clarification Questions Generated:</span>
                  <ul className="questions-list">
                    {clarifications.questions.map((q, i) => (
                      <li key={i}>{q}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

