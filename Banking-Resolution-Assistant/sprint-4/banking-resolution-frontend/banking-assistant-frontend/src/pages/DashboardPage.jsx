
import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  getComplaints,
  getEscalatedComplaintIds,
} from '../services/api';
import '../styles/DashboardPage.css';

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

        if (isMounted) {
          setComplaints(visibleComplaints);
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

  const handleComplaintClick = (complaintId) => {
    navigate(`/complaints/${complaintId}`);
  };

  // Build dashboard content outside the JSX to avoid nested ternaries.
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
          onClick={() => setRefreshKey((current) => current + 1)}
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
        {complaints.map((complaint) => (
          <button
            type="button"
            className="complaint-list-item"
            key={complaint.complaint_id}
            onClick={() =>
              handleComplaintClick(complaint.complaint_id)
            }
          >
            <span className="complaint-list-title">
              {complaint.description ||
                `Complaint #${complaint.complaint_id}`}
            </span>

            <span className="complaint-list-arrow">
              View details →
            </span>
          </button>
        ))}
      </div>
    );
  }

  return (
    <main className="dashboard-page">
      {/* Dashboard Heading */}
      <section className="dashboard-heading">
        <div>
          <p className="dashboard-eyebrow">CASE MANAGEMENT</p>

          <h1>Complaint Dashboard</h1>

          <p className="dashboard-subtitle">
            View and manage customer complaints.
          </p>
        </div>

        <button
          type="button"
          className="dashboard-refresh"
          onClick={() => setRefreshKey((current) => current + 1)}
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
