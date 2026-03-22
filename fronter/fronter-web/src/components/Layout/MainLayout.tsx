import { useState, useRef, useEffect } from 'react';
import { Outlet, useNavigate, useLocation } from 'react-router-dom';
import { Layout, Menu, Button, message, Drawer, Badge } from 'antd';
import {
  BookOutlined,
  CarOutlined,
  RobotOutlined,
  WarningOutlined,
  DisconnectOutlined,
  ExperimentOutlined,
  FileTextOutlined,
} from '@ant-design/icons';
import type { MenuProps } from 'antd';
import { useCommandStore } from '@/stores/useCommandStore';
import { useTrainingStore } from '@/stores/useTrainingStore';
import { useTrainingPolling } from '@/hooks/useTrainingPolling';
import { commandApi } from '@/services/api';
import LogViewer from '@/components/LogViewer';
import styles from './MainLayout.module.css';

const { Sider, Content } = Layout;

type MenuItem = Required<MenuProps>['items'][number];

const menuItems: MenuItem[] = [
  {
    key: '/tutorial',
    icon: <BookOutlined />,
    label: '教程',
  },
  {
    key: '/chassis-control',
    icon: <CarOutlined />,
    label: '底盘控制',
  },
  {
    key: '/robot-control',
    icon: <RobotOutlined />,
    label: '机械臂控制',
  },
  {
    key: '/training',
    icon: <ExperimentOutlined />,
    label: '模型训练',
  },
];

function MainLayout() {
  const navigate = useNavigate();
  const location = useLocation();
  const [collapsed, setCollapsed] = useState(false);
  const [siderWidth, setSiderWidth] = useState(260); // 默认宽度 260px
  const [isResizing, setIsResizing] = useState(false);
  const startXRef = useRef(0);
  const startWidthRef = useRef(260);

  const teleopCommandId = useCommandStore((s) => s.teleopCommandId);
  const setTeleopCommandId = useCommandStore((s) => s.setTeleopCommandId);
  const recordCommandId = useCommandStore((s) => s.recordCommandId);
  const setRecordCommandId = useCommandStore((s) => s.setRecordCommandId);
  const robotControlTab = useCommandStore((s) => s.robotControlTab);

  const showEmergencyFloating =
    location.pathname.startsWith('/robot-control') &&
    (robotControlTab === 'teleoperation' || robotControlTab === 'recording');

  // 数据采集页（含倒计时）用 recordCommandId，遥操页用 teleopCommandId，保证急停/泄力始终可用且优先级最高
  const emergencyCommandId =
    robotControlTab === 'recording' && recordCommandId
      ? recordCommandId
      : teleopCommandId;

  /** 急停：调用 POST /api/commands/emergency-hold，后端向子进程发 SIGUSR1，从动臂保持当前位置 */
  const handleEmergencyHold = async () => {
    if (!emergencyCommandId) {
      message.warning(robotControlTab === 'recording' ? '当前无数据采集会话' : '当前无遥操作会话');
      return;
    }
    try {
      const res = await fetch('/api/commands/emergency-hold', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ commandId: emergencyCommandId }),
      });
      const result = await res.json();
      if (result.code === 0) {
        message.success('已急停，机械臂保持当前位置');
      } else {
        message.error(result.message || '急停失败');
      }
    } catch (e: any) {
      message.error(`急停失败: ${e.message}`);
    }
  };

  /** 泄力：调用 POST /api/commands/stop，后端发 SIGTERM，子进程执行 robot.disconnect() 卸力并关串口；泄力后需重新开始遥操/录制 */
  const handleReleaseTorque = async () => {
    if (!emergencyCommandId) {
      message.warning(robotControlTab === 'recording' ? '当前无数据采集会话' : '当前无遥操作会话');
      return;
    }
    try {
      const res = await fetch('/api/commands/stop', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ commandId: emergencyCommandId }),
      });
      const result = await res.json();
      if (result.code === 0) {
        message.success('已泄力，请重新连接并启动以再次控制');
        if (robotControlTab === 'recording') setRecordCommandId(null);
        else setTeleopCommandId(null);
      } else {
        message.error(result.message || '泄力失败');
      }
    } catch (e: any) {
      message.error(`泄力失败: ${e.message}`);
    }
  };

  // 训练全局状态与轮询（与当前页无关，保证切页后仍拉取日志）
  useTrainingPolling();
  const trainingCommandId = useTrainingStore((s) => s.trainingCommandId);
  const trainingLogLines = useTrainingStore((s) => s.trainingLogLines);
  const trainingStatus = useTrainingStore((s) => s.trainingStatus);
  const setTrainingStatus = useTrainingStore((s) => s.setTrainingStatus);
  const [trainingDrawerOpen, setTrainingDrawerOpen] = useState(false);
  const [stoppingTraining, setStoppingTraining] = useState(false);

  const handleStopTraining = async () => {
    if (!trainingCommandId) return;
    setStoppingTraining(true);
    try {
      const res = await commandApi.stop(trainingCommandId);
      if (res.data?.code === 0) {
        setTrainingStatus('stopped');
        message.success('已发送终止指令');
      } else {
        message.error(res.data?.message || '终止失败');
      }
    } catch (e: any) {
      message.error(e.message || '终止失败');
    } finally {
      setStoppingTraining(false);
    }
  };

  // 获取当前选中的菜单项
  const getSelectedKey = () => {
    const path = location.pathname;
    if (path.startsWith('/tutorial')) return '/tutorial';
    if (path.startsWith('/chassis-control')) return '/chassis-control';
    if (path.startsWith('/robot-control')) return '/robot-control';
    if (path.startsWith('/training')) return '/training';
    return '/tutorial';
  };

  const handleMenuClick: MenuProps['onClick'] = ({ key }) => {
    navigate(key);
  };

  // 开始拖动
  const handleMouseDown = (e: React.MouseEvent) => {
    e.preventDefault();
    setIsResizing(true);
    startXRef.current = e.clientX;
    startWidthRef.current = siderWidth;
  };

  // 拖动中
  const handleMouseMove = (e: MouseEvent) => {
    if (!isResizing) return;

    const delta = e.clientX - startXRef.current;
    const newWidth = startWidthRef.current + delta;

    // 限制宽度范围：200px - 500px
    if (newWidth >= 200 && newWidth <= 500) {
      setSiderWidth(newWidth);
    }
  };

  // 结束拖动
  const handleMouseUp = () => {
    setIsResizing(false);
  };

  // 添加和移除事件监听
  useEffect(() => {
    if (isResizing) {
      document.addEventListener('mousemove', handleMouseMove);
      document.addEventListener('mouseup', handleMouseUp);
      document.body.style.cursor = 'col-resize';
      document.body.style.userSelect = 'none';
    } else {
      document.removeEventListener('mousemove', handleMouseMove);
      document.removeEventListener('mouseup', handleMouseUp);
      document.body.style.cursor = '';
      document.body.style.userSelect = '';
    }

    return () => {
      document.removeEventListener('mousemove', handleMouseMove);
      document.removeEventListener('mouseup', handleMouseUp);
      document.body.style.cursor = '';
      document.body.style.userSelect = '';
    };
  }, [isResizing]);

  return (
    <>
    <Layout className={styles.layout}>
      <Sider
        collapsible
        collapsed={collapsed}
        onCollapse={setCollapsed}
        theme="light"
        width={siderWidth}
        className={styles.sider}
        style={{ position: 'relative' }}
      >
        <div className={styles.siderInner}>
          <div className={styles.siderHeader}>
            {collapsed ? (
              <div className={styles.collapsedText}>机器人</div>
            ) : (
              <div className={styles.titleText} style={{ fontSize: `${Math.max(12, Math.min(18, siderWidth / 18))}px` }}>
                机器人{'\n'}控制面板
              </div>
            )}
          </div>
          <div className={styles.siderMenuWrap}>
            <Menu
              mode="inline"
              selectedKeys={[getSelectedKey()]}
              items={menuItems}
              onClick={handleMenuClick}
              style={{ borderRight: 0 }}
            />
          </div>

        </div>

        {/* 拖动手柄 */}
        {!collapsed && (
          <div
            className={styles.resizeHandle}
            onMouseDown={handleMouseDown}
          />
        )}
      </Sider>
      <Layout>
        <Content className={styles.content}>
          <Outlet />
        </Content>
      </Layout>
    </Layout>

    {/* 急停/泄力：仅在「遥操机械臂」「数据采集」标签页显示 */}
    {showEmergencyFloating && (
    <div className={styles.emergencyFloating}>
      <div className={styles.emergencyFloatingTitle}>安全操作</div>
      <Button
        type="primary"
        danger
        size="large"
        icon={<WarningOutlined />}
        onClick={handleEmergencyHold}
        disabled={!emergencyCommandId}
        className={styles.emergencyHoldBtn}
      >
        急停
      </Button>
      <Button
        type="primary"
        size="large"
        icon={<DisconnectOutlined />}
        onClick={handleReleaseTorque}
        disabled={!emergencyCommandId}
        className={styles.releaseTorqueBtn}
      >
        泄力
      </Button>
    </div>
    )}

    {/* 训练中：任意页可点开查看日志 */}
    {trainingCommandId && (
      <>
        <Button
          type="primary"
          size="small"
          icon={<FileTextOutlined />}
          onClick={() => setTrainingDrawerOpen(true)}
          style={{
            position: 'fixed',
            right: 24,
            bottom: 24,
            zIndex: 999,
          }}
        >
          <Badge status={trainingStatus === 'running' ? 'processing' : 'default'} text="训练日志" />
        </Button>
        <Drawer
          title="训练日志"
          placement="right"
          width="60%"
          open={trainingDrawerOpen}
          onClose={() => setTrainingDrawerOpen(false)}
          extra={
            trainingStatus === 'running' ? (
              <Button danger size="small" loading={stoppingTraining} onClick={handleStopTraining}>
                终止
              </Button>
            ) : null
          }
        >
          <LogViewer logs={trainingLogLines} height={500} />
        </Drawer>
      </>
    )}
    </>
  );
}

export default MainLayout;
