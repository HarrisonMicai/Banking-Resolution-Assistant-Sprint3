
import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  getComplaints,
  getEscalatedComplaintIds,
} from '../services/api';
import '../styles/DashboardPage.css';

// Priority sorting order.
const PRIORITY_ORDER = {
  HIGH: 1,
  MEDIUM: 2,
  LOW: 3,
};

// Return the appropriate CSS class for each priority.
function getPriorityClass(priority) {
  switch (String(priority || '').toUpperCase()) {
    case 'HIGH':
      return 'priority-high';
    case 'MEDIUM':
      return 'priority-medium';
    case 'LOW':
      return 'priority-low';
    default:
      return 'priority-unknown';
  }
}

function DashboardPage() {
  const [complaints, setComplaints] = useState([]);
  const [role, setRole] = useState('analyst');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [refreshKey, setRefreshKey] = useState(0);

  const navigate = useNavigate();

  const isSupervisor = role === 'supervisor';

  useEffect(() => {
    let isMounted = true;

    const fetchComplaints = async () => {
      setLoading(true);
      setError('');

      try {
        // Retrieve all complaints from FastAPI.
        const allComplaints = await getComplaints();

        let visibleComplaints = allComplaints;

        // Filter complaints for the Supervisor dashboard.
        if (role === 'supervisor') {
          const escalatedIds = await getEscalatedComplaintIds(
            'supervisor-demo-001',
            'supervisor'
          );

          const escalatedIdSet = new Set(
            escalatedIds.map(Number)
          );

          visibleComplaints = allComplaints.filter((complaint) =>
            escalatedIdSet.has(Number(complaint.complaint_id))
          );
        }

        // Sort by priority: HIGH, MEDIUM, LOW.
        // Unknown priorities appear last.
        const sortedComplaints = [...visibleComplaints].sort(
          (a, b) => {
            const priorityA =
              PRIORITY_ORDER[
                String(a.priority || '').toUpperCase()
              ] ?? 99;

            const priorityB =
              PRIORITY_ORDER[
                String(b.priority || '').toUpperCase()
              ] ?? 99;

            return priorityA - priorityB;
          }
        );

        if (isMounted) {
          setComplaints(sortedComplaints);
        }
      } catch (err) {
        console.error('Error fetching complaints:', err);

        if (isMounted) {
          setError(
            err.response?.data?.detail ||
              'Unable to load complaints. Please try again.'
          );
        }
      } finally {
        if (isMounted) {
          setLoading(false);
        }
      }
    };

    fetchComplaints();

    return () => {
      isMounted = false;
    };
  }, [role, refreshKey]);

  // Navigate to the selected complaint.
  const handleComplaintClick = (complaintId) => {
    navigate(`/complaints/${complaintId}`);
  };

  // Refresh dashboard data.
  const handleRefresh = () => {
    setRefreshKey((current) => current + 1);
  };

  // Determine which content to display.
  let complaintContent;

  if (loading) {
    complaintContent = (
      <div className="dashboard-message">
        <span className="dashboard-loader" />
        <p>Loading complaints...</p>
      </div>
    );
  } else if (error) {
    complaintContent = (
      <div className="dashboard-message dashboard-error">
        <p>{error}</p>

        <button
          type="button"
          onClick={handleRefresh}
        >
          Try again
        </button>
      </div>
    );
  } else if (complaints.length === 0) {
    complaintContent = (
      <div className="dashboard-empty">
        <div className="dashboard-empty-icon">✓</div>

        <h3>No complaints found</h3>

        <p>
          {isSupervisor
            ? 'There are currently no complaints with recorded escalations.'
            : 'No complaints have been submitted yet.'}
        </p>
      </div>
    );
  } else {
    complaintContent = (
      <div className="complaint-list">
        {complaints.map((complaint) => {
          const priority = String(
            complaint.priority || 'UNSPECIFIED'
          ).toUpperCase();

          return (
            <button
              type="button"
              className="complaint-list-item"
              key={complaint.complaint_id}
              onClick={() =>
                handleComplaintClick(complaint.complaint_id)
              }
            >
              {/* Priority appears first on the left. */}
              <span
                className={`priority-badge ${getPriorityClass(
                  priority
                )}`}
              >
                <span className="priority-dot" />
                {priority}
              </span>

              {/* Complaint description. */}
              <span className="complaint-list-title">
                {complaint.description ||
                  `Complaint #${complaint.complaint_id}`}
              </span>

              {/* Navigation indicator on the right. */}
              <span className="complaint-list-arrow">
                View details →
              </span>
            </button>
          );
        })}
      </div>
    );
  }

  return (
    <main className="dashboard-page">
      {/* Dashboard Heading */}
      <section className="dashboard-heading">
        <div>
          <p className="dashboard-eyebrow">
            CASE MANAGEMENT
          </p>

          <h1>Complaint Dashboard</h1>

          <p className="dashboard-subtitle">
            View and manage customer complaints.
          </p>
        </div>

        <button
          type="button"
          className="dashboard-refresh"
          onClick={handleRefresh}
          disabled={loading}
        >
          Refresh
        </button>
      </section>

      {/* Role Selector */}
      <section className="dashboard-role-section">
        <div className="dashboard-role-heading">
          <h2>Dashboard View</h2>

          <span>
            {isSupervisor
              ? 'Supervisor access'
              : 'Analyst access'}
          </span>
        </div>

        <div className="dashboard-role-switch">
          <button
            type="button"
            className={!isSupervisor ? 'active' : ''}
            onClick={() => setRole('analyst')}
            aria-pressed={!isSupervisor}
          >
            Analyst
          </button>

          <button
            type="button"
            className={isSupervisor ? 'active' : ''}
            onClick={() => setRole('supervisor')}
            aria-pressed={isSupervisor}
          >
            Supervisor
          </button>
        </div>
      </section>

      {/* Complaint List */}
      <section className="dashboard-list-card">
        <div className="dashboard-list-header">
          <div>
            <h2>
              {isSupervisor
                ? 'Escalated Complaints'
                : 'All Complaints'}
            </h2>

            <p>
              {isSupervisor
                ? 'Complaints that have been escalated for supervisor review.'
                : 'All complaints submitted through the application.'}
            </p>
          </div>

          {!loading && !error && (
            <span className="dashboard-count">
              {complaints.length}{' '}
              {complaints.length === 1 ? 'case' : 'cases'}
            </span>
          )}
        </div>

        <div className="dashboard-list-content">
          {complaintContent}
        </div>
      </section>
    </main>
  );
}

export default DashboardPage;
