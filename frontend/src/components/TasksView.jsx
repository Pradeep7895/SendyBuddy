import React, { useState, useEffect, useRef } from 'react';
import { fetchTasks, updateTask, deleteTask } from '../services/api';

export default function TasksView({ showToast }) {
  const [tasks, setTasks] = useState([]);
  const [filterStatus, setFilterStatus] = useState('');
  const [isLoading, setIsLoading] = useState(true);
  const [taskToDelete, setTaskToDelete] = useState(null);
  const [isDeleting, setIsDeleting] = useState(false);
  const [loadError, setLoadError] = useState(false);
  const requestNumber = useRef(0);

  const loadTasks = async () => {
    const request = ++requestNumber.current;
    setIsLoading(true);
    try {
      const data = await fetchTasks(filterStatus || null);
      if (request !== requestNumber.current) return;
      setTasks(data.tasks || []);
      setLoadError(false);
    } catch (err) {
      if (request !== requestNumber.current) return;
      setLoadError(true);
      showToast(`Failed to load tasks: ${err.message}`, 'error');
    } finally {
      if (request === requestNumber.current) setIsLoading(false);
    }
  };

  useEffect(() => {
    loadTasks();
    return () => { requestNumber.current += 1; };
  }, [filterStatus]);

  const handleToggleStatus = async (task) => {
    const nextStatus = task.status === 'completed' ? 'pending' : 'completed';
    try {
      await updateTask(task.id, { status: nextStatus });
      showToast(`Task status updated to ${nextStatus}`, 'success');
      loadTasks();
    } catch (err) {
      showToast(`Failed to update task: ${err.message}`, 'error');
    }
  };

  const handleConfirmDelete = async () => {
    if (!taskToDelete) return;
    setIsDeleting(true);
    try {
      await deleteTask(taskToDelete.id);
      showToast('Task deleted successfully', 'success');
      setTasks((prev) => prev.filter((t) => t.id !== taskToDelete.id));
      setTaskToDelete(null);
    } catch (err) {
      showToast(`Failed to delete task: ${err.message}`, 'error');
    } finally {
      setIsDeleting(false);
    }
  };


  return (
    <div className="tasks-view-container">
      <div className="view-header">
        <div>
          <h2>✅ Action Items & Task Database</h2>
          <p className="view-subtitle">PostgreSQL-persisted action items autonomously extracted from your emails.</p>
        </div>

        <div className="tasks-controls-row">
          <select
            className="select-status-filter"
            value={filterStatus}
            onChange={(e) => setFilterStatus(e.target.value)}
          >
            <option value="">All Statuses</option>
            <option value="pending">Pending</option>
            <option value="in_progress">In Progress</option>
            <option value="completed">Completed</option>
          </select>
          <button className="btn-secondary" onClick={loadTasks} disabled={isLoading}>
            ↻ Refresh
          </button>
        </div>
      </div>

      {loadError && <div role="alert">
        Tasks could not be refreshed. Any displayed tasks are from the last successful load and may use a previous filter.
        <button onClick={loadTasks} disabled={isLoading}>Retry</button>
      </div>}
      {isLoading ? (
        <div className="loading-state">
          <div className="spinner"></div>
          <p>Querying PostgreSQL Database...</p>
        </div>
      ) : tasks.length === 0 && loadError ? null : tasks.length === 0 ? (
        <div className="empty-state">
          <span className="empty-icon">📝</span>
          <h4>No Tasks Logged</h4>
          <p>Process emails containing action items or tasks to populate this database automatically.</p>
        </div>
      ) : (
        <div className="tasks-table-container">
          <table className="tasks-table">
            <thead>
              <tr>
                <th style={{ width: '40px' }}>Done</th>
                <th>Task Title & Description</th>
                <th>Owner</th>
                <th>Due Date</th>
                <th>Priority</th>
                <th>Status</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {tasks.map((task) => (
                <tr key={task.id} className={task.status === 'completed' ? 'task-row-completed' : ''}>
                  <td>
                    <input
                      type="checkbox"
                      checked={task.status === 'completed'}
                      onChange={() => handleToggleStatus(task)}
                    />
                  </td>
                  <td>
                    <div className="task-name-bold">{task.title}</div>
                    {task.description && task.description !== task.title && (
                      <div className="task-desc-sub">{task.description}</div>
                    )}
                  </td>
                  <td>
                    <span className="owner-badge">{task.owner || 'Unassigned'}</span>
                  </td>
                  <td>
                    <span className="due-date-text">
                      {task.due_date ? new Date(task.due_date).toLocaleDateString() : 'None'}
                    </span>
                  </td>
                  <td>
                    <span className={`task-badge priority-${task.priority}`}>
                      {task.priority || 'medium'}
                    </span>
                  </td>
                  <td>
                    <span className={`status-pill pill-${task.status}`}>
                      {task.status}
                    </span>
                  </td>
                  <td>
                    <button
                      className="btn-delete-task"
                      onClick={() => setTaskToDelete(task)}
                      title="Delete Task"
                    >
                      🗑️
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Modern Confirmation Modal for Task Deletion */}
      {taskToDelete && (
        <div className="modal-overlay" onClick={() => !isDeleting && setTaskToDelete(null)}>
          <div className="confirm-perm-modal" onClick={(e) => e.stopPropagation()}>
            <div className="confirm-perm-header">
              <span className="confirm-perm-icon">🗑️</span>
              <h3>Delete Task?</h3>
            </div>
            <div className="confirm-perm-body">
              <p>Are you sure you want to delete this task? This action cannot be undone.</p>
              <div className="task-delete-preview-box">
                <span className="task-delete-preview-title">{taskToDelete.title}</span>
                {taskToDelete.description && taskToDelete.description !== taskToDelete.title && (
                  <span className="task-delete-preview-desc">{taskToDelete.description}</span>
                )}
              </div>
            </div>
            <div className="confirm-perm-footer">
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setTaskToDelete(null)}
                disabled={isDeleting}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn-danger-confirm"
                onClick={handleConfirmDelete}
                disabled={isDeleting}
              >
                {isDeleting ? 'Deleting...' : 'Delete Task'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}


