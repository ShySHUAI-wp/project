import { Routes, Route, Navigate } from 'react-router-dom';
import MainLayout from './components/Layout/MainLayout';
import Tutorial from './pages/Tutorial';
import ChassisControl from './pages/ChassisControl';
import RobotControl from './pages/RobotControl';
import Training from './pages/Training';

function AppRouter() {
  return (
    <Routes>
      <Route path="/" element={<MainLayout />}>
        <Route index element={<Navigate to="/tutorial" replace />} />
        <Route path="tutorial/*" element={<Tutorial />} />
        <Route path="chassis-control" element={<ChassisControl />} />
        <Route path="robot-control/*" element={<RobotControl />} />
        <Route path="training" element={<Training />} />
      </Route>
    </Routes>
  );
}

export default AppRouter;
