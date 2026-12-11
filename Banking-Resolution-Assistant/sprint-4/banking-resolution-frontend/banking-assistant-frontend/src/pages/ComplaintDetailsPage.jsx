
import { useEffect, useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { getComplaint } from '../services/api';

function ComplaintDetailsPage() {
  const { complaintId } = useParams();
  const navigate = useNavigate();

  const [complaint, setComplaint] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    const fetchComplaint = async () => {
      try {
        const data = await getComplaint(complaintId);
        setComplaint(data);
      } catch (err) {
        console.error('Error fetching complaint:', err);
        setError('Unable to load complaint details.');
      } finally {
        setLoading(false);
      }
    };

    fetchComplaint();
  }, [complaintId]);

  if (loading) {
    return <div className="container p-4">Loading complaint...</div>;
  }

  if (error) {
    return <div className="container p-4 text-danger">{error}</div>;
  }

  if (!complaint) {
    return <div className="container p-4">Complaint not found.</div>;
  }

  return (
    <div className="container p-4">
      <button
        className="btn btn-outline-secondary mb-4"
        onClick={() => navigate('/dashboard')}
      >
        Back to Dashboard
      </button>

      <h2>Complaint #{complaint.complaint_id}</h2>

      <div className="card shadow-sm mt-3">
        <div className="card-body">
          <p><strong>Customer ID:</strong> {complaint.customer_id}</p>
          <p><strong>Account ID:</strong> {complaint.account_id}</p>
          <p><strong>Category:</strong> {complaint.category}</p>
          <p><strong>Priority:</strong> {complaint.priority}</p>
          <p><strong>Status:</strong> {complaint.status}</p>
          <hr />
          <h5>Description</h5>
          <p>{complaint.description}</p>
        </div>
      </div>
    </div>
  );
}

export default ComplaintDetailsPage;
