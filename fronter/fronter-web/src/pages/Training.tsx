import { useState, useEffect } from 'react';
import {
  Form,
  Input,
  Button,
  InputNumber,
  Select,
  Card,
  Divider,
  message,
  Space,
  Typography,
} from 'antd';
import { PlayCircleOutlined, StopOutlined } from '@ant-design/icons';
import LogViewer from '@/components/LogViewer';
import { useTrainingStore } from '@/stores/useTrainingStore';
import { trainApi, commandApi } from '@/services/api';
import type { TrainDatasetItem } from '@/types';

interface TrainingFormValues {
  dataset_name: string;
  episode_index: number | undefined; // undefined = 全部
  policy_type: string;
  job_name: string;
  output_dir: string;
  steps: number;
  batch_size: number;
  device: string;
  wandb_enable: boolean;
  dataset_revision: string;
}

const POLICY_OPTIONS = [
  { value: 'act', label: 'ACT' },
  // 其他模型保留接口，后续扩展
];

function Training() {
  const [form] = Form.useForm<TrainingFormValues>();
  const [datasets, setDatasets] = useState<TrainDatasetItem[]>([]);
  const [loadingDatasets, setLoadingDatasets] = useState(true);
  const [starting, setStarting] = useState(false);
  const [stopping, setStopping] = useState(false);

  const trainingCommandId = useTrainingStore((s) => s.trainingCommandId);
  const trainingLogLines = useTrainingStore((s) => s.trainingLogLines);
  const trainingStatus = useTrainingStore((s) => s.trainingStatus);
  const lastCommand = useTrainingStore((s) => s.lastCommand);
  const setTrainingCommandId = useTrainingStore((s) => s.setTrainingCommandId);
  const setTrainingLogLines = useTrainingStore((s) => s.setTrainingLogLines);
  const setTrainingStatus = useTrainingStore((s) => s.setTrainingStatus);
  const setLastCommand = useTrainingStore((s) => s.setLastCommand);
  const resetTraining = useTrainingStore((s) => s.resetTraining);

  const isRunning = trainingStatus === 'running';

  useEffect(() => {
    let cancelled = false;
    setLoadingDatasets(true);
    trainApi
      .listDatasets()
      .then((res) => {
        if (cancelled) return;
        if (res.data?.code === 0 && res.data?.data?.datasets) {
          setDatasets(res.data.data.datasets);
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingDatasets(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const handleStart = async () => {
    try {
      const values = await form.validateFields();
      setStarting(true);

      const params = {
        dataset_name: values.dataset_name,
        episode_index:
          values.episode_index === undefined ||
          values.episode_index === null ||
          values.episode_index === -1
            ? undefined
            : Number(values.episode_index),
        policy_type: values.policy_type || 'act',
        job_name: values.job_name,
        output_dir: values.output_dir || `outputs/train/${values.job_name}`,
        steps: values.steps ?? 300000,
        batch_size: values.batch_size ?? 4,
        device: values.device ?? 'cuda',
        wandb_enable: values.wandb_enable ?? false,
        push_to_hub: false,
        dataset_revision: values.dataset_revision ?? 'v3.0',
      };

      const res = await trainApi.start(params);
      if (res.data?.code !== 0 || !res.data?.data) {
        throw new Error(res.data?.message || '启动训练失败');
      }

      const { commandId, command } = res.data.data;
      setTrainingLogLines([]);
      setTrainingCommandId(commandId);
      setLastCommand(command);
      setTrainingStatus('running');
      console.log('[Training] 完整命令行:', command);
      message.success('训练已启动，可切换页面，日志将持续更新');
    } catch (e: any) {
      message.error(e.message || '启动训练失败');
      console.error('[Training]', e);
    } finally {
      setStarting(false);
    }
  };

  const handleStop = async () => {
    if (!trainingCommandId) return;
    setStopping(true);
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
      setStopping(false);
    }
  };

  const handleClearLogs = () => {
    setTrainingLogLines([]);
  };

  const handleReset = () => {
    resetTraining();
    form.resetFields();
  };

  const selectedDataset = datasets.find((d) => d.name === form.getFieldValue('dataset_name'));
  const episodeOptions = selectedDataset?.episodes ?? [];

  return (
    <div style={{ padding: '0 16px' }}>
      <Typography.Title level={2}>模型训练</Typography.Title>
      <Card title="训练配置与日志">
        <Form
          form={form}
          layout="vertical"
          initialValues={{
            dataset_name: undefined,
            episode_index: -1,
            policy_type: 'act',
            job_name: 'act_so100_test1',
            output_dir: 'outputs/train/act_so100_test1',
            steps: 300000,
            batch_size: 4,
            device: 'cuda',
            wandb_enable: false,
            dataset_revision: 'v3.0',
          }}
        >
          <Divider>数据集</Divider>
          <Form.Item
            name="dataset_name"
            label="数据集"
            rules={[{ required: true, message: '请选择数据集' }]}
            extra="与数据采集中的命名一致，来自 ~/.cache/huggingface/lerobot"
          >
            <Select
              placeholder="选择已采集的数据集"
              loading={loadingDatasets}
              disabled={isRunning}
              options={datasets.map((d) => ({ value: d.name, label: d.name }))}
            />
          </Form.Item>
          <Form.Item
            name="episode_index"
            label="Episode（可选）"
            extra="不选则使用该数据集下全部 episode；选则训练指定 episode"
          >
            <Select
              placeholder="全部"
              allowClear
              disabled={isRunning}
              options={[
                { value: -1, label: '全部' },
                ...episodeOptions.map((ep, i) => ({
                  value: i,
                  label: `${ep} (第 ${i + 1} 个)`,
                })),
              ]}
            />
          </Form.Item>

          <Divider>策略与训练参数</Divider>
          <Form.Item name="policy_type" label="模型类型">
            <Select
              options={POLICY_OPTIONS}
              disabled={isRunning}
            />
          </Form.Item>
          <Form.Item
            name="job_name"
            label="任务名称"
            rules={[{ required: true, message: '请输入任务名称' }]}
          >
            <Input placeholder="act_so100_test1" disabled={isRunning} />
          </Form.Item>
          <Form.Item name="output_dir" label="输出目录">
            <Input placeholder="outputs/train/act_so100_test1" disabled={isRunning} />
          </Form.Item>
          <Space size="large">
            <Form.Item name="steps" label="训练步数" style={{ marginBottom: 0 }}>
              <InputNumber min={1000} max={2000000} disabled={isRunning} />
            </Form.Item>
            <Form.Item name="batch_size" label="Batch Size" style={{ marginBottom: 0 }}>
              <InputNumber min={1} max={128} disabled={isRunning} />
            </Form.Item>
            <Form.Item name="device" label="Device" style={{ marginBottom: 0 }}>
              <Select
                options={[
                  { value: 'cuda', label: 'cuda' },
                  { value: 'cpu', label: 'cpu' },
                ]}
                style={{ width: 120 }}
                disabled={isRunning}
              />
            </Form.Item>
          </Space>
          <Form.Item name="dataset_revision" label="Dataset Revision">
            <Input placeholder="v3.0" disabled={isRunning} />
          </Form.Item>

          <Divider>控制</Divider>
          <Space size="middle" style={{ marginBottom: 16 }}>
            <Button
              type="primary"
              icon={<PlayCircleOutlined />}
              onClick={handleStart}
              loading={starting}
              disabled={isRunning}
            >
              开始训练
            </Button>
            <Button
              danger
              icon={<StopOutlined />}
              onClick={handleStop}
              loading={stopping}
              disabled={!trainingCommandId || trainingStatus !== 'running'}
            >
              终止
            </Button>
            {!isRunning && trainingStatus !== 'idle' && (
              <Button onClick={handleReset}>重置</Button>
            )}
          </Space>

          {lastCommand && (
            <Card size="small" title="完整命令行" style={{ marginBottom: 16 }}>
              <pre
                style={{
                  margin: 0,
                  padding: 12,
                  background: '#1e1e1e',
                  color: '#d4d4d4',
                  fontSize: 12,
                  fontFamily: 'Consolas, Monaco, "Courier New", monospace',
                  borderRadius: 4,
                  overflow: 'auto',
                }}
              >
                {lastCommand}
              </pre>
            </Card>
          )}

          <Card size="small" title="训练日志">
            <LogViewer
              logs={trainingLogLines}
              height={400}
              onClear={isRunning ? undefined : handleClearLogs}
            />
          </Card>
        </Form>
      </Card>
    </div>
  );
}

export default Training;
