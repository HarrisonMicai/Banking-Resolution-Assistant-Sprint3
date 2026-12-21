
import axios from 'axios';

// Base connection to the FastAPI backend
const api = axios.create({
  baseURL: 'http://127.0.0.1:8000',
  headers: {
    'Content-Type': 'application/json',
  },
});

// ================================
// COMPLAINT ENDPOINTS
// ================================

// Retrieve all complaints
export const getComplaints = async () => {
  const response = await api.get('/complaints');
  return response.data;
};

// Retrieve one complaint
export const getComplaint = async (complaintId) => {
  const response = await api.get(`/complaints/${complaintId}`);
  return response.data;
};

// Update complaint status
export const updateComplaintStatus = async (complaintId, payload) => {
  const response = await api.patch(
    `/complaints/${complaintId}/status`,
    payload
  );
  return response.data;
};

// Retrieve complaint status history
export const getComplaintStatusHistory = async (complaintId) => {
  const response = await api.get(
    `/complaints/${complaintId}/status-history`
  );
  return response.data;
};

// ================================
// SUPERVISOR DASHBOARD
// ================================

// Retrieve complaint IDs that have been escalated
export const getEscalatedComplaintIds = async (actorId, actorRole) => {
  const response = await api.get(
    '/agent/supervisor/complaint-ids',
    {
      headers: {
        'X-Actor-ID': actorId,
        'X-Actor-Role': actorRole,
      },
    }
  );

  return response.data.complaint_ids;
};

// ================================
// AGENT WORKFLOW ENDPOINTS
// ================================

// Start the agent workflow
export const startAgentWorkflow = async (
  workflowData,
  actorId,
  actorRole
) => {
  const response = await api.post(
    '/agent/workflows',
    workflowData,
    {
      headers: {
        'X-Actor-ID': actorId,
        'X-Actor-Role': actorRole,
      },
    }
  );

  return response.data;
};

// Resume workflow after human review
export const resumeAgentWorkflow = async (
  threadId,
  decision,
  rationale = '',
  actorId,
  actorRole
) => {
  const response = await api.post(
    `/agent/workflows/${encodeURIComponent(threadId)}/resume`,
    {
      decision,
      rationale,
    },
    {
      headers: {
        'X-Actor-ID': actorId,
        'X-Actor-Role': actorRole,
      },
    }
  );

  return response.data;
};

export default api;
