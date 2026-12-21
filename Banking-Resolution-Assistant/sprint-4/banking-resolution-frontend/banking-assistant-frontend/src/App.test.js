import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import DashboardPage from './pages/DashboardPage';

import {
  getComplaints,
  getEscalatedComplaintIds,
} from './services/api';

jest.mock('./services/api', () => ({
  getComplaints: jest.fn(),
  getEscalatedComplaintIds: jest.fn(),
}));

const mockComplaints = [
  {
    complaint_id: 1,
    description: 'Low priority complaint',
    priority: 'LOW',
  },
  {
    complaint_id: 2,
    description: 'High priority complaint',
    priority: 'HIGH',
  },
  {
    complaint_id: 3,
    description: 'Medium priority complaint',
    priority: 'MEDIUM',
  },
];

function renderDashboard() {
  return render(
    <MemoryRouter>
      <DashboardPage />
    </MemoryRouter>
  );
}

beforeEach(() => {
  jest.clearAllMocks();
});

test('analyst sees all complaints sorted by priority', async () => {
  getComplaints.mockResolvedValue(mockComplaints);

  renderDashboard();

  expect(
    await screen.findByText('High priority complaint')
  ).toBeInTheDocument();

  expect(screen.getByText('All Complaints')).toBeInTheDocument();
  expect(screen.getByText('Medium priority complaint')).toBeInTheDocument();
  expect(screen.getByText('Low priority complaint')).toBeInTheDocument();

  const complaintItems = document.querySelectorAll('.complaint-list-item');

  expect(
    Array.from(complaintItems).map((item) => item.textContent)
  ).toEqual([
    expect.stringContaining('High priority complaint'),
    expect.stringContaining('Medium priority complaint'),
    expect.stringContaining('Low priority complaint'),
  ]);

  expect(getComplaints).toHaveBeenCalledTimes(1);
  expect(getEscalatedComplaintIds).not.toHaveBeenCalled();
});

test('supervisor sees only escalated complaints', async () => {
  getComplaints.mockResolvedValue(mockComplaints);
  getEscalatedComplaintIds.mockResolvedValue([2]);

  renderDashboard();

  fireEvent.click(screen.getByRole('button', { name: 'Supervisor' }));

  expect(
    await screen.findByText('High priority complaint')
  ).toBeInTheDocument();

  expect(screen.getByText('Escalated Complaints')).toBeInTheDocument();
  expect(screen.queryByText('Medium priority complaint')).not.toBeInTheDocument();
  expect(screen.queryByText('Low priority complaint')).not.toBeInTheDocument();

  expect(getEscalatedComplaintIds).toHaveBeenCalledWith(
    'supervisor-demo-001',
    'supervisor'
  );
});

test('displays a loading message while complaints are being retrieved', () => {
  getComplaints.mockReturnValue(new Promise(() => {}));

  renderDashboard();

  expect(screen.getByText('Loading complaints...')).toBeInTheDocument();
});

test('displays an error message when the API request fails', async () => {
  getComplaints.mockRejectedValue(
    new Error('Network error')
  );

  renderDashboard();

  expect(
    await screen.findByText(
      'Unable to load complaints. Please try again.'
    )
  ).toBeInTheDocument();

  expect(
    screen.getByRole('button', { name: 'Try again' })
  ).toBeInTheDocument();
});

test('refresh button retrieves complaints again', async () => {
  getComplaints.mockResolvedValue(mockComplaints);

  renderDashboard();

  await screen.findByText('High priority complaint');

  fireEvent.click(screen.getByRole('button', { name: 'Refresh' }));

  await waitFor(() => {
    expect(getComplaints).toHaveBeenCalledTimes(2);
  });
});