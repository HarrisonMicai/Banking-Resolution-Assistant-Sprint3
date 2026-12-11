
import { useEffect, useState } from 'react';
import { getComplaints } from '../services/api';
import { useNavigate } from 'react-router-dom';

function DashboardPage() {
  const [complaints, setComplaints] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const navigate = useNavigate();

  useEffect(() => {
    const fetchComplaints = async () => {
      try {
        const data = await getComplaints();
        setComplaints(data);
      } catch (err) {
        console.error('Error fetching complaints:', err);
        setError('Unable to load complaints. Please try again.');
      } finally {
        setLoading(false);
      }
    };

    fetchComplaints();
  }, []);

  if (loading) {
    return <div className="container p-4">Loading complaints...</div>;
  }

  if (error) {
    return <div className="container p-4 text-danger">{error}</div>;
  }

  return (
    <div className="container-fluid p-4">
      <h2 className="mb-4">Complaint Dashboard</h2>

      <div className="card shadow-sm">
        <div className="card-header bg-white">
          <h5 className="mb-0">All Complaints</h5>
        </div>

        <div className="card-body">
          {complaints.length === 0 ? (
            <p className="text-muted mb-0">No complaints found.</p>
          ) : (
            <div className="table-responsive">
              <table className="table table-hover align-middle">
                <thead>
                  <tr>
                    <th>Complaint ID</th>
                    <th>Customer ID</th>
                    <th>Account ID</th>
                    <th>Category</th>
                    <th>Priority</th>
                    <th>Status</th>
                    <th>Description</th>
                  </tr>
                </thead>

                <tbody>
                  {complaints.map((complaint) => (
                    <tr  key={complaint.complaint_id}
  onClick={() => navigate(`/complaints/${complaint.complaint_id}`)}
  style={{ cursor: 'pointer' }}>
                      <td>#{complaint.complaint_id}</td>
                      <td>{complaint.customer_id}</td>
                      <td>{complaint.account_id}</td>
                      <td>{complaint.category}</td>
                      <td>{complaint.priority}</td>
                      <td>
                        <span className="badge bg-secondary">
                          {complaint.status}
                        </span>
                      </td>
                      <td>{complaint.description}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export default DashboardPage;
