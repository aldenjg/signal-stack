import { Link, Route, Routes } from "react-router-dom";
import CreateIncident from "./pages/CreateIncident";
import Dashboard from "./pages/Dashboard";
import IncidentDetail from "./pages/IncidentDetail";
import IncidentList from "./pages/IncidentList";

export default function App() {
  return (
    <div className="app">
      <header className="app-header">
        <Link to="/" className="brand">
          SignalStack
        </Link>
        <nav className="nav">
          <Link to="/">Dashboard</Link>
          <Link to="/incidents">Incidents</Link>
          <Link to="/incidents/new" className="nav-cta">
            New incident
          </Link>
        </nav>
      </header>
      <main className="app-main">
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/incidents" element={<IncidentList />} />
          <Route path="/incidents/new" element={<CreateIncident />} />
          <Route path="/incidents/:id" element={<IncidentDetail />} />
        </Routes>
      </main>
    </div>
  );
}
