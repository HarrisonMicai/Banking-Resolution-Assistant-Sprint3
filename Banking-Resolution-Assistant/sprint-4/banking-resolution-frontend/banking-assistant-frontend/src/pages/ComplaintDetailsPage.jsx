
import { useEffect, useState, useCallback } from 'react';
import { useParams, useNavigate } from 'react-router-dom';

import AgentWorkflowPanel from '../components/analyst/AgentWorkflowPanel';
import {
  getComplaint,
  updateComplaintStatus
} from '../services/api';

import '../styles/ComplaintDetailsPage.css';

function ComplaintDetailsPage() {
  const { complaintId } = useParams();
  const navigate = useNavigate();

  const [complaint, setComplaint] = useState(null);
  const [newStatus, setNewStatus] = useState('');
  const [notes, setNotes] = useState('');

  const [loading, setLoading] = useState(true);
  const [updating, setUpdating] = useState(false);

  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  // Matches the backend ComplaintStatus.valid_transitions()
  const validTransitions = {
    SUBMITTED: ['UNDER_REVIEW', 'REJECTED'],
    UNDER_REVIEW: ['RESOLVED', 'CLOSED', 'REJECTED'],
    RESOLVED: ['CLOSED'],
    CLOSED: [],
    REJECTED: []
  };

  // Fetch complaint details using Axios
  const fetchComplaint = useCallback(async () => {
    setLoading(true);
    setError('');

    try {
      const data = await getComplaint(complaintId);

      setComplaint(data);
      setNewStatus('');
    } catch (err) {
      console.error('Error fetching complaint:', err);
      setError('Unable to load complaint details.');
      setComplaint(null);
    } finally {
      setLoading(false);
    }
  }, [complaintId]);

  useEffect(() => {
    fetchComplaint();
  }, [fetchComplaint]);

  // Determine available next statuses
  const availableStatuses = complaint
    ? validTransitions[complaint.status] || []
    : [];

  // Format status labels
  const formatStatus = (status) => {
    if (!status) return 'Unknown';

    return status
      .replaceAll('_', ' ')
      .toLowerCase()
      .replace(/\b\w/g, (letter) => letter.toUpperCase());
  };

  // Assign a color class based on complaint status
  const getStatusClass = (status) => {
    switch (status) {
      case 'SUBMITTED':
        return 'status-submitted';

      case 'UNDER_REVIEW':
        return 'status-review';

      case 'RESOLVED':
        return 'status-resolved';

      case 'CLOSED':
        return 'status-closed';

      case 'REJECTED':
        return 'status-rejected';

      default:
        return 'status-default';
    }
  };

  // Submit status update using Axios
  const handleStatusUpdate = async () => {
    if (
      !newStatus ||
      !availableStatuses.includes(newStatus)
    ) {
      return;
    }

    setUpdating(true);
    setError('');
    setMessage('');

    try {
      const updatedComplaint = await updateComplaintStatus(
        complaintId,
        {
          new_status: newStatus,
          notes: notes || null
        }
      );

      setComplaint(updatedComplaint);
      setNewStatus('');
      setNotes('');

      setMessage('Complaint status updated successfully!');
    } catch (err) {
      console.error('Error updating status:', err);

      setError(
        err.response?.data?.detail ||
          'Unable to update complaint status.'
      );
    } finally {
      setUpdating(false);
    }
  };

  // Loading state
  if (loading) {
    return (
      <main className="complaint-details-page">
        <div className="details-loading">
          <span className="details-loader" />
          <p>Loading complaint details...</p>
        </div>
      </main>
    );
  }

  // Error / missing complaint state
  if (!complaint) {
    return (
      <main className="complaint-details-page">
        <div className="details-error-card">
          <h2>Unable to Load Complaint</h2>
          <p>{error || 'Complaint not found.'}</p>

          <button
            type="button"
            className="details-back-button"
            onClick={() => navigate('/dashboard')}
          >
            ← Back to Dashboard
          </button>

          <button
            type="button"
            className="details-retry-button"
            onClick={fetchComplaint}
          >
            Try Again
          </button>
        </div>
      </main>
    );
  }

  return (
    <main className="complaint-details-page">

      {/* Back navigation */}
      <button
        type="button"
        className="details-back-button"
        onClick={() => navigate('/dashboard')}
      >
        ← Back to Dashboard
      </button>

      {/* Page heading */}
      <section className="details-page-heading">
        <div>
          <p className="details-eyebrow">CASE MANAGEMENT</p>

          <h1>
            Complaint #{complaint.complaint_id}
          </h1>

          <p className="details-subtitle">
            Review complaint information and manage its resolution.
          </p>
        </div>

        <span
          className={`complaint-status-badge ${getStatusClass(
            complaint.status
          )}`}
        >
          {formatStatus(complaint.status)}
        </span>
      </section>

      {/* Complaint information */}
      <section className="details-card">
        <div className="details-card-header">
          <div>
            <h2>Complaint Information</h2>
            <p>Customer and complaint details</p>
          </div>
        </div>

        <div className="details-card-body">

          <div className="complaint-info-grid">
            <div className="complaint-info-item">
              <span className="info-label">Complaint ID</span>
              <span className="info-value">
                #{complaint.complaint_id}
              </span>
            </div>

            <div className="complaint-info-item">
              <span className="info-label">Customer ID</span>
              <span className="info-value">
                {complaint.customer_id ?? 'Not available'}
              </span>
            </div>

            <div className="complaint-info-item">
              <span className="info-label">Account ID</span>
              <span className="info-value">
                {complaint.account_id ?? 'Not available'}
              </span>
            </div>

            <div className="complaint-info-item">
              <span className="info-label">Category</span>
              <span className="info-value">
                {complaint.category || 'Not specified'}
              </span>
            </div>

            <div className="complaint-info-item">
              <span className="info-label">Priority</span>
              <span
                className={`priority-badge priority-${(
                  complaint.priority || 'unknown'
                ).toLowerCase()}`}
              >
                {complaint.priority || 'Not specified'}
              </span>
            </div>

            <div className="complaint-info-item">
              <span className="info-label">Current Status</span>
              <span
                className={`complaint-status-badge ${getStatusClass(
                  complaint.status
                )}`}
              >
                {formatStatus(complaint.status)}
              </span>
            </div>
          </div>

          <div className="complaint-description">
            <h3>Complaint Description</h3>
            <p>
              {complaint.description || 'No description provided.'}
            </p>
          </div>
        </div>
      </section>

      {/* Status update section */}
      <section className="status-update-card">
        <div className="details-card-header">
          <div>
            <h2>Update Complaint Status</h2>
            <p>Manage the complaint's current status.</p>
          </div>
        </div>

        <div className="status-update-body">

          {message && (
            <div className="details-alert details-alert-success">
              {message}
            </div>
          )}

          {error && (
            <div className="details-alert details-alert-error">
              {error}
            </div>
          )}

          {availableStatuses.length > 0 ? (
            <>
              <div className="status-form-group">
                <label htmlFor="newStatus">
                  New Status
                </label>

                <select
                  id="newStatus"
                  value={newStatus}
                  onChange={(e) => setNewStatus(e.target.value)}
                  disabled={updating}
                >
                  <option value="">Select a status</option>

                  {availableStatuses.map((status) => (
                    <option key={status} value={status}>
                      {formatStatus(status)}
                    </option>
                  ))}
                </select>
              </div>

              <div className="status-form-group">
                <label htmlFor="statusNotes">
                  Notes <span>(Optional)</span>
                </label>

                <textarea
                  id="statusNotes"
                  rows="2"
                  placeholder="Enter notes about this status change..."
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  disabled={updating}
                />
              </div>

              <div className="status-form-actions">
                <button
                  type="button"
                  className="status-update-button"
                  onClick={handleStatusUpdate}
                  disabled={
                    updating ||
                    !newStatus ||
                    !availableStatuses.includes(newStatus)
                  }
                >
                  {updating ? 'Updating...' : 'Update Status'}
                </button>
              </div>
            </>
          ) : (
            <div className="status-final-message">
              <span className="final-status-icon">✓</span>

              <div>
                <strong>No further status changes available</strong>
                <p>
                  This complaint has reached a final status.
                </p>
              </div>
            </div>
          )}
        </div>
      </section>

      {/* AI Agent Workflow Panel */}
        <AgentWorkflowPanel complaintId={complaintId} />
      

    </main>
  );
}

export default ComplaintDetailsPage;
