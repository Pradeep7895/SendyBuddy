import React, { useEffect, useState } from 'react';
import { fetchSendOperations, reconcileSend, fetchActionHistory, reconcileAction } from '../services/api';

export default function DeliveryStatus() {
  const [operations, setOperations] = useState([]);
  const [actions, setActions] = useState([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const load = async () => {
    setBusy(true);
    try {
      const [sends, history] = await Promise.all([fetchSendOperations(), fetchActionHistory()]);
      setOperations(sends.operations); setActions(history.actions); setError('');
    }
    catch (e) { setError(e.message); }
    finally { setBusy(false); }
  };
  const checkAction = async (id) => {
    setBusy(true);
    try {
      const updated = await reconcileAction(id);
      setActions(rows => rows.map(row => row.id === id ? updated : row));
      setError('');
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  };
  useEffect(() => { load(); }, []);
  const check = async (id) => {
    setBusy(true);
    try {
      const updated = await reconcileSend(id);
      setOperations(rows => rows.map(row => row.operation_id === id ? updated : row));
      setError('');
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  };
  return <section className="tasks-view-container">
    <h2>Delivery status</h2>
    <p>Recent send attempts are retained across sign-ins. An unknown outcome needs verification before another attempt. Checking Gmail never resends a message.</p>
    <button onClick={load} disabled={busy}>Refresh status</button>
    {error && <p role="alert">{error}</p>}
    {!busy && !error && operations.length === 0 && <p>No recorded send attempts.</p>}
    <ul>{operations.map(op => <li key={op.operation_id}>
      <p><strong>{op.status}</strong> — {new Date(op.created_at * 1000).toLocaleString()}</p>
      <p>Operation {op.operation_id.slice(0, 12)}</p>
      {op.status === 'confirmed' && <p>Gmail confirmed sending. {op.result?.local_record_saved === false && 'A local email copy is unavailable.'}</p>}
      {op.status === 'failed' && <p>No dispatch occurred. You can submit a new send attempt.</p>}
      {['pending', 'dispatching', 'unknown'].includes(op.status) && <>
        <p>Sending is not confirmed. A missing Gmail search result can reflect an indexing delay.</p>
        <button disabled={busy} onClick={() => check(op.operation_id)}>Check Gmail outcome</button>
      </>}
    </li>)}</ul>
    <h3>Meeting and task approvals</h3>
    <p>Recent approval history is kept for 30 days. Checking an outcome never creates a new meeting or task.</p>
    {!busy && !error && actions.length === 0 && <p>No recorded approvals.</p>}
    <ul>{actions.map(action => <li key={action.id}>
      <p><strong>{action.kind}: {action.status}</strong> — {action.payload.summary || action.payload.title}</p>
      {action.error && <p>{action.error}</p>}
      {['executing', 'unknown', 'failed'].includes(action.status) &&
        <button disabled={busy} onClick={() => checkAction(action.id)}>Check action outcome</button>}
    </li>)}</ul>
  </section>;
}
