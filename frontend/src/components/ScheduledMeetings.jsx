import { calendarLink } from '../security.js';
import React from 'react';

export default function ScheduledMeetings({ meetings, error, loadMeetings }) {
  const isLoading = meetings == null && !error;

  const formatMeetingTime = (meeting) => {
    if (meeting.is_all_day) {
      return `${meeting.start_time} (All Day Event)`;
    }
    try {
      const start = new Date(meeting.start_time);
      const end = new Date(meeting.end_time);
      const options = {
        weekday: 'short',
        month: 'short',
        day: 'numeric',
        hour: 'numeric',
        minute: '2-digit'
      };
      return `${start.toLocaleDateString(undefined, options)} - ${end.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`;
    } catch (e) {
      return `${meeting.start_time} - ${meeting.end_time}`;
    }
  };

  return (
    <div className="meetings-view-container">
      <div className="view-header">
        <div>
          <h2>📅 Scheduled Meetings (Next 30 Days)</h2>
          <p className="view-subtitle">Upcoming Google Calendar events with attendee details and invitations.</p>
        </div>
        <button className="btn-secondary" onClick={loadMeetings} disabled={isLoading}>
          {isLoading ? 'Refreshing...' : '↻ Refresh Calendar'}
        </button>
      </div>

      {isLoading ? (
        <div className="loading-state">
          <div className="spinner"></div>
          <p>Querying Google Calendar API v3...</p>
        </div>
      ) : error ? (
        <p role="alert">Calendar events could not be loaded. Use Refresh Calendar to retry.</p>
      ) : meetings.length === 0 ? (
        <div className="empty-state">
          <span className="empty-icon">🏖️</span>
          <h4>No Upcoming Meetings</h4>
          <p>You have no scheduled meetings in the next 30 days.</p>
        </div>
      ) : (
        <div className="meetings-grid">
          {meetings.map((meeting) => (
            <div key={meeting.id} className="meeting-card">
              <div className="meeting-card-header">
                <h4 className="meeting-title">{meeting.summary || '(Untitled Event)'}</h4>
                {meeting.recurring && (
                  <span className="recurring-badge" title="Recurring Event">🔁 Recurring</span>
                )}
                {meeting.is_all_day && (
                  <span className="allday-badge">All-day</span>
                )}
              </div>

              <div className="meeting-time-row">
                <span className="time-icon">🕒</span>
                <span className="time-text">{formatMeetingTime(meeting)}</span>
              </div>

              <div className="meeting-location-row">
                <span className="loc-icon">📍</span>
                <span className="loc-text">{meeting.location || 'Google Meet'}</span>
              </div>

              {/* Attendees formatting: show first 3 + count (Prompt 21) */}
              <div className="meeting-attendees-row">
                <span className="att-icon">👥</span>
                <div className="attendee-badges-list">
                  {meeting.displayed_attendees && meeting.displayed_attendees.length > 0 ? (
                    <>
                      {meeting.displayed_attendees.map((att, idx) => (
                        <span key={idx} className="attendee-pill" title={att}>
                          {att.split('@')[0]}
                        </span>
                      ))}
                      {meeting.remaining_count > 0 && (
                        <span className="attendee-more-pill" title={`${meeting.remaining_count} more attendees`}>
                          +{meeting.remaining_count} more
                        </span>
                      )}
                    </>
                  ) : (
                    <span className="text-muted">No attendees listed</span>
                  )}
                </div>
              </div>

              {calendarLink(meeting.htmlLink) && (
                <div className="meeting-card-footer">
                  <a
                    href={calendarLink(meeting.htmlLink)}
                    target="_blank"
                    rel="noreferrer"
                    className="btn-calendar-link"
                  >
                    Open in Google Calendar ↗
                  </a>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

