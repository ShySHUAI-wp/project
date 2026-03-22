import { useState, useEffect } from 'react';
import { Typography, Tabs, Card } from 'antd';
import type { TabsProps } from 'antd';
import PortFinder from '@/components/PortFinder';
import CameraFinder from '@/components/CameraFinder';
import Calibrate from '@/components/Calibrate';
import Teleoperate from '@/components/Teleoperate';
import Record from '@/components/Record';
import DatasetMerge from '@/components/DatasetMerge';
import LogViewer from '@/components/LogViewer';
import { useCommandStore } from '@/stores/useCommandStore';

const { Title } = Typography;

function RobotControl() {
  const [logs, setLogs] = useState<string[]>([]);
  const [activeTab, setActiveTab] = useState<string>('port-finder');
  const setRobotControlTab = useCommandStore((s) => s.setRobotControlTab);

  useEffect(() => {
    setRobotControlTab(activeTab);
    return () => setRobotControlTab(null);
  }, [activeTab, setRobotControlTab]);

  const handlePortsChange = (ports: string[]) => {
    addLog(`发现 ${ports.length} 个端口`);
  };

  const handleCamerasChange = (cameras: any[]) => {
    addLog(`发现 ${cameras.length} 个相机`);
  };

  const addLog = (message: string) => {
    setLogs((prev) => [...prev, `[${new Date().toLocaleTimeString()}] ${message}`]);
  };

  const handleClearLogs = () => {
    setLogs([]);
  };

  const tabItems: TabsProps['items'] = [
    {
      key: 'port-finder',
      label: '查找端口',
      children: (
        <div>
          <PortFinder
            onPortsChange={handlePortsChange}
            onLog={addLog}
          />
        </div>
      ),
    },
    {
      key: 'camera-finder',
      label: '查找相机',
      children: (
        <div>
          <CameraFinder
            onCamerasChange={handleCamerasChange}
            onLog={addLog}
          />
        </div>
      ),
    },
    {
      key: 'calibration',
      label: '校准机械臂',
      children: (
        <div>
          <Calibrate onLog={addLog} />
        </div>
      ),
    },
    {
      key: 'teleoperation',
      label: '遥操机械臂',
      children: (
        <div>
          <Teleoperate onLog={addLog} />
        </div>
      ),
    },
    {
      key: 'recording',
      label: '数据采集',
      children: (
        <div>
          <Record onLog={addLog} />
        </div>
      ),
    },
    {
      key: 'dataset-merge',
      label: '数据集合并',
      children: (
        <div>
          <DatasetMerge onLog={addLog} />
        </div>
      ),
    },
  ];

  return (
    <div>
      <Title level={2}>机械臂控制</Title>
      <Tabs activeKey={activeTab} onChange={setActiveTab} items={tabItems} />

      {/* 日志查看器 */}
      <Card title="日志输出" style={{ marginTop: 16 }}>
        <LogViewer logs={logs} height={300} onClear={handleClearLogs} />
      </Card>
    </div>
  );
}

export default RobotControl;
