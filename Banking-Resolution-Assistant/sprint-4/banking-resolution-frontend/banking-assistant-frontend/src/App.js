
import { Routes, Route, Navigate } from 'react-router-dom';

import Header from './components/layout/Header';
import DashboardPage from './pages/DashboardPage';
import ComplaintDetailsPage from './pages/ComplaintDetailsPage';

import './App.css';

function App() {
  return (
    <div className="App">
      <Header />

      <Routes>
        <Route path="/" element={<Navigate to="/dashboard" replace />} />

        <Route path="/dashboard" element={<DashboardPage />} />

        <Route
          path="/complaints/:complaintId"
          element={<ComplaintDetailsPage />}
        />
      </Routes>
    </div>
  );
}

export default App;
