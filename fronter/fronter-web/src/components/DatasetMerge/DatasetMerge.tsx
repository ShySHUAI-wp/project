import { useEffect, useMemo, useRef, useState, useCallback } from 'react';
import {
  Button,
  Card,
  Checkbox,
  Form,
  Input,
  message,
  Select,
  Space,
  Table,
  Tag,
  Typography,
  Divider,
  Radio,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { CopyOutlined, ReloadOutlined, PlayCircleOutlined } from '@ant-design/icons';

import LogViewer from '@/components/LogViewer';
import { commandApi, datasetApi } from '@/services/api';

const { Text, Title } = Typography;

type DatasetStatus = 'flat' | 'nested_single' | 'nested_multi' | 'invalid';

interface LocalDatasetItem {
  name: string;
  path: string;
  status: DatasetStatus;
  episodes: string[];
}

interface DatasetMergeProps {
  onLog?: (message: string) => void;
}

function statusTag(status: DatasetStatus) {
  switch (status) {
    case 'flat':
      return <Tag color="green">已压平</Tag>;
    case 'nested_single':
      return <Tag color="orange">需压平(单集)</Tag>;
    case 'nested_multi':
      return <Tag color="volcano">多集(需处理)</Tag>;
    case 'invalid':
    default:
      return <Tag color="red">不可用</Tag>;
  }
}

function buildGpufreeActCmd(params: {
  datasetRepoId: string;
  datasetDirName: string;
  outputSubdir: string;
  jobName: string;
  steps: number;
  batchSize: number;
  numWorkers: number;
  device: 'cuda' | 'cpu';
}) {
  const rootPrefix = '/root/gpufree-data';
  return `lerobot-train \\
--dataset.repo_id=${params.datasetRepoId} \\
--dataset.root=${rootPrefix}/${params.datasetDirName} \\
--dataset.streaming=False \\
--dataset.revision=v3.0 \\
--policy.type=act \\
--output_dir=${rootPrefix}/lerobot/outputs/act/${params.outputSubdir} \\
--job_name=${params.jobName} \\
--policy.device=${params.device} \\
--wandb.enable=false \\
--policy.push_to_hub=false \\
--steps=${params.steps} \\
--batch_size=${params.batchSize} \\
--num_workers=${params.numWorkers}`;
}

function buildGpufreePi05Cmd(params: {
  datasetRepoId: string;
  datasetDirName: string;
  outputSubdir: string;
  jobName: string;
  steps: number;
  batchSize: number;
  numWorkers: number;
  device: 'cuda' | 'cpu';
  pretrainedPath: string;
  compileModel: boolean;
  gradientCheckpointing: boolean;
  dtype: 'bfloat16' | 'float32';
  tokenizerMaxLength: number;
  normalizationMapping: string;
  logFreq: number;
}) {
  const rootPrefix = '/root/gpufree-data';
  return `lerobot-train \\
--dataset.repo_id=${params.datasetRepoId} \\
--dataset.root=${rootPrefix}/${params.datasetDirName} \\
--dataset.streaming=False \\
--dataset.revision=v3.0 \\
--policy.type=pi05 \\
--output_dir=${rootPrefix}/lerobot/outputs/pi05/${params.outputSubdir} \\
--job_name=${params.jobName} \\
--policy.device=${params.device} \\
--wandb.enable=false \\
--policy.push_to_hub=false \\
--steps=${params.steps} \\
--batch_size=${params.batchSize} \\
--policy.pretrained_path=${params.pretrainedPath} \\
--policy.compile_model=${params.compileModel ? 'true' : 'false'} \\
--policy.gradient_checkpointing=${params.gradientCheckpointing ? 'true' : 'false'} \\
--policy.dtype=${params.dtype} \\
--num_workers=${params.numWorkers} \\
--policy.tokenizer_max_length=${params.tokenizerMaxLength} \\
--policy.normalization_mapping='${params.normalizationMapping}' \\
--log_freq=${params.logFreq}`;
}

function DatasetMerge({ onLog }: DatasetMergeProps) {
  const [loadingList, setLoadingList] = useState(false);
  const [cacheRoot, setCacheRoot] = useState<string>('');
  const [datasets, setDatasets] = useState<LocalDatasetItem[]>([]);
  const [selected, setSelected] = useState<string[]>([]);

  const [newRepoId, setNewRepoId] = useState<string>('merged_dataset');
  const [autoFlatten, setAutoFlatten] = useState<boolean>(true);

  // 任务执行（后端 command_manager）
  const [commandId, setCommandId] = useState<string | null>(null);
  const [commandLine, setCommandLine] = useState<string>('');
  const [status, setStatus] = useState<'idle' | 'running' | 'completed' | 'failed' | 'stopped' | 'error'>('idle');
  const [logs, setLogs] = useState<string[]>([]);
  const pollingRef = useRef<number | null>(null);

  // 算力自由训练指令生成
  const [modelType, setModelType] = useState<'act' | 'pi05'>('act');

  const defaultDatasetDirName = useMemo(() => {
    // 训练平台建议用 “下划线版本”，避免点号在某些脚本里被误处理
    return (newRepoId || 'merged_dataset').replace(/\./g, '_');
  }, [newRepoId]);

  const [actForm] = Form.useForm();
  const [pi05Form] = Form.useForm();

  // 表单当前值快照（独立管理，避免 ACT / PI0.5 互相干扰）
  const [actValues, setActValues] = useState<any>({});
  const [pi05Values, setPi05Values] = useState<any>({});

  // 当前生成的训练指令字符串，由“确定配置”按钮触发更新（ACT 与 PI0.5 各自独立）
  const [actCmd, setActCmd] = useState<string>('');
  const [pi05Cmd, setPi05Cmd] = useState<string>('');

  const refresh = async () => {
    setLoadingList(true);
    try {
      const res = await datasetApi.listLocal();
      if (res.data?.code === 0) {
        setCacheRoot(res.data.data?.root || '');
        setDatasets((res.data.data?.datasets || []) as LocalDatasetItem[]);
        onLog?.('已刷新本地数据集列表');
      } else {
        message.error(res.data?.message || '刷新失败');
      }
    } catch (e: any) {
      message.error(`刷新失败: ${e.message}`);
    } finally {
      setLoadingList(false);
    }
  };

  useEffect(() => {
    refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // 轮询命令输出（不影响训练：完全独立的 commandId）
  useEffect(() => {
    if (!commandId) return;
    if (pollingRef.current) window.clearInterval(pollingRef.current);

    pollingRef.current = window.setInterval(async () => {
      try {
        const offset = logs.length;
        const out = await commandApi.getOutput(commandId, offset, 2000);
        if (out.data?.code === 0) {
          const lines = out.data.data || [];
          if (lines.length > 0) setLogs((prev) => [...prev, ...lines]);
        }

        const st = await commandApi.getStatus(commandId);
        if (st.data?.code === 0) {
          const s = st.data.data?.status;
          if (s) setStatus(s);
        }
      } catch {
        // 忽略单次轮询错误，避免影响页面操作
      }
    }, 1500);

    return () => {
      if (pollingRef.current) window.clearInterval(pollingRef.current);
      pollingRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [commandId]);

  const columns: ColumnsType<LocalDatasetItem> = [
    { title: '数据集', dataIndex: 'name', key: 'name' },
    {
      title: '结构',
      dataIndex: 'status',
      key: 'status',
      render: (v: DatasetStatus) => statusTag(v),
    },
    {
      title: 'episodes',
      dataIndex: 'episodes',
      key: 'episodes',
      render: (eps: string[]) =>
        eps && eps.length > 0 ? <Text code>{eps.join(', ')}</Text> : <Text type="secondary">-</Text>,
    },
  ];

  const startMerge = async () => {
    if (selected.length < 2) {
      message.warning('请至少选择 2 个数据集');
      return;
    }
    if (!newRepoId || newRepoId.trim() === '') {
      message.warning('请填写合并后数据集名称');
      return;
    }
    setLogs([]);
    setStatus('running');
    setCommandId(null);
    setCommandLine('');

    try {
      const res = await datasetApi.merge({
        new_repo_id: newRepoId.trim(),
        repo_ids: selected,
        flatten: autoFlatten,
      });
      if (res.data?.code === 0) {
        const data = res.data.data;
        setCommandId(data.commandId);
        setCommandLine(data.command);
        onLog?.(`开始合并数据集：${selected.join(', ')} -> ${newRepoId.trim()}`);
        message.success('已启动合并任务，可在下方查看日志');

        // 初始化训练命令生成表单默认值（便于用户复制到算力自由）
        actForm.setFieldsValue({
          datasetRepoId: newRepoId.trim(),
          datasetDirName: defaultDatasetDirName,
          outputSubdir: `${newRepoId.trim()}_act`,
          jobName: `${newRepoId.trim()}_act`,
          steps: 300000,
          batchSize: 4,
          numWorkers: 4,
          device: 'cuda',
        });
        pi05Form.setFieldsValue({
          datasetRepoId: `${newRepoId.trim()}_pi0.5`,
          datasetDirName: defaultDatasetDirName,
          outputSubdir: `${newRepoId.trim()}_pi05`,
          jobName: `${newRepoId.trim()}_pi05`,
          steps: 4000,
          batchSize: 32,
          numWorkers: 4,
          device: 'cuda',
          pretrainedPath: '/root/data/models/pi05_base',
          compileModel: true,
          gradientCheckpointing: true,
          dtype: 'bfloat16',
          tokenizerMaxLength: 64,
          normalizationMapping: '{"ACTION": "MEAN_STD", "STATE": "MEAN_STD", "VISUAL": "IDENTITY"}',
          logFreq: 20,
        });
      } else {
        message.error(res.data?.message || '启动失败');
        setStatus('failed');
      }
    } catch (e: any) {
      message.error(`启动失败: ${e.message}`);
      setStatus('failed');
    }
  };

  const handleCopy = async (text: string) => {
    await navigator.clipboard.writeText(text);
    message.success('已复制到剪贴板');
  };

  const mergedOutputPath = useMemo(() => {
    if (!cacheRoot || !newRepoId) return '';
    return `${cacheRoot}/${newRepoId}`;
  }, [cacheRoot, newRepoId]);

  // 根据当前表单值生成训练指令（仅在点击“确定配置”时调用）
  const rebuildGpufreeCmd = useCallback(() => {
    if (modelType === 'act') {
      const v = actValues;
      const cmd = buildGpufreeActCmd({
        datasetRepoId: v.datasetRepoId || '2.27-100',
        datasetDirName: v.datasetDirName || defaultDatasetDirName,
        outputSubdir: v.outputSubdir || '2.27_dataset_test_act',
        jobName: v.jobName || 'act_so100_test2-27-100',
        steps: Number(v.steps ?? 300000) || 300000,
        batchSize: Number(v.batchSize ?? 4) || 4,
        numWorkers: Number(v.numWorkers ?? 4) || 4,
        device: v.device || 'cuda',
      });
      setActCmd(cmd);
    } else {
      const v = pi05Values;
      const cmd = buildGpufreePi05Cmd({
        datasetRepoId: v.datasetRepoId || '2.27_dataset_100_pi0.5',
        datasetDirName: v.datasetDirName || defaultDatasetDirName,
        outputSubdir: v.outputSubdir || '2.27_dataset_test_pi0.5',
        jobName: v.jobName || '2.27_dataset_100_pi0.5',
        steps: Number(v.steps ?? 4000) || 4000,
        batchSize: Number(v.batchSize ?? 32) || 32,
        numWorkers: Number(v.numWorkers ?? 4) || 4,
        device: v.device || 'cuda',
        pretrainedPath: v.pretrainedPath || '/root/data/models/pi05_base',
        compileModel: v.compileModel ?? true,
        gradientCheckpointing: v.gradientCheckpointing ?? true,
        dtype: v.dtype || 'bfloat16',
        tokenizerMaxLength: Number(v.tokenizerMaxLength ?? 64) || 64,
        normalizationMapping:
          v.normalizationMapping ||
          '{"ACTION": "MEAN_STD", "STATE": "MEAN_STD", "VISUAL": "IDENTITY"}',
        logFreq: Number(v.logFreq ?? 20) || 20,
      });
      setPi05Cmd(cmd);
    }
  }, [modelType, actValues, pi05Values, defaultDatasetDirName]);

  // 初始化表单默认值：使用你提供的示例指令作为初始值，用户可在此基础上修改
  useEffect(() => {
    const actInit = {
      datasetRepoId: '2.27-100',
      datasetDirName: '2_27_dataset_100',
      outputSubdir: '2.27_dataset_test_act',
      jobName: 'act_so100_test2-27-100',
      steps: 300000,
      batchSize: 4,
      numWorkers: 4,
      device: 'cuda',
    };
    const pi05Init = {
      datasetRepoId: '2.27_dataset_100_pi0.5',
      datasetDirName: '2.27_dataset_100',
      outputSubdir: '2.27_dataset_test_pi0.5',
      jobName: '2.27_dataset_100_pi0.5',
      steps: 4000,
      batchSize: 32,
      numWorkers: 4,
      device: 'cuda',
      pretrainedPath: '/root/data/models/pi05_base',
      compileModel: true,
      gradientCheckpointing: true,
      dtype: 'bfloat16',
      tokenizerMaxLength: 64,
      normalizationMapping:
        '{"ACTION": "MEAN_STD", "STATE": "MEAN_STD", "VISUAL": "IDENTITY"}',
      logFreq: 20,
    };

    actForm.setFieldsValue(actInit);
    pi05Form.setFieldsValue(pi05Init);
    setActValues(actInit);
    setPi05Values(pi05Init);
    // 初始化一次命令行
    setActCmd(
      buildGpufreeActCmd({
        datasetRepoId: '2.27-100',
        datasetDirName: '2_27_dataset_100',
        outputSubdir: '2.27_dataset_test_act',
        jobName: 'act_so100_test2-27-100',
        steps: 300000,
        batchSize: 4,
        numWorkers: 4,
        device: 'cuda',
      })
    );
    setPi05Cmd(
      buildGpufreePi05Cmd({
        datasetRepoId: '2.27_dataset_100_pi0.5',
        datasetDirName: '2.27_dataset_100',
        outputSubdir: '2.27_dataset_test_pi0.5',
        jobName: '2.27_dataset_100_pi0.5',
        steps: 4000,
        batchSize: 32,
        numWorkers: 4,
        device: 'cuda',
        pretrainedPath: '/root/data/models/pi05_base',
        compileModel: true,
        gradientCheckpointing: true,
        dtype: 'bfloat16',
        tokenizerMaxLength: 64,
        normalizationMapping:
          '{"ACTION": "MEAN_STD", "STATE": "MEAN_STD", "VISUAL": "IDENTITY"}',
        logFreq: 20,
      })
    );
  }, []);

  return (
    <div>
      <Title level={4}>数据集合并</Title>
      <Text type="secondary">
        该页面用于将本地缓存数据集合并为一个新的 v3.0 数据集。可选“自动压平”以修复
        <Text code>xxx_000000</Text> 目录层级问题。合并任务在后端以子进程异步执行，不会影响正在进行的模型训练进程。
      </Text>

      <Card style={{ marginTop: 12 }} title="选择要合并的数据集">
        <Space style={{ marginBottom: 12 }}>
          <Button icon={<ReloadOutlined />} loading={loadingList} onClick={refresh}>
            刷新
          </Button>
          <Text type="secondary">本地缓存根目录：{cacheRoot ? <Text code>{cacheRoot}</Text> : '-'}</Text>
        </Space>

        <Table
          rowKey="name"
          size="small"
          columns={columns}
          dataSource={datasets}
          pagination={{ pageSize: 8 }}
          rowSelection={{
            selectedRowKeys: selected,
            onChange: (keys) => setSelected(keys as string[]),
            getCheckboxProps: (record) => ({ disabled: record.status === 'invalid' }),
          }}
        />

        <Divider />

        <Space direction="vertical" style={{ width: '100%' }} size={12}>
          <div>
            <Text strong>合并后数据集命名（repo_id）</Text>
            <Input
              style={{ marginTop: 6 }}
              value={newRepoId}
              onChange={(e) => setNewRepoId(e.target.value)}
              placeholder="例如 merged_2_24_and_2_27_100"
            />
            <div style={{ marginTop: 6 }}>
              <Text type="secondary">
                合并完成后默认会生成到：{mergedOutputPath ? <Text code>{mergedOutputPath}</Text> : '-'}
              </Text>
            </div>
          </div>

          <Checkbox checked={autoFlatten} onChange={(e) => setAutoFlatten(e.target.checked)}>
            自动压平数据集（修复 <Text code>repo/repo_000000/meta/info.json</Text> 这种结构）
          </Checkbox>

          <Button
            type="primary"
            icon={<PlayCircleOutlined />}
            onClick={startMerge}
            disabled={status === 'running'}
          >
            开始合并
          </Button>
        </Space>
      </Card>

      <Card style={{ marginTop: 12 }} title="执行日志与命令">
        <Space direction="vertical" style={{ width: '100%' }}>
          <div>
            <Text strong>后端执行命令（自动使用 lerobot 虚拟环境）</Text>
            <div style={{ marginTop: 6 }}>
              <Input.TextArea value={commandLine} rows={3} readOnly placeholder="启动后会显示构造的命令行" />
              <div style={{ marginTop: 6 }}>
                <Button
                  icon={<CopyOutlined />}
                  onClick={() => handleCopy(commandLine)}
                  disabled={!commandLine}
                >
                  复制命令
                </Button>
                <Text style={{ marginLeft: 12 }}>
                  状态：<Text code>{status}</Text> {commandId ? <>（commandId: <Text code>{commandId}</Text>）</> : null}
                </Text>
              </div>
            </div>
          </div>
          <LogViewer logs={logs} height={320} onClear={() => setLogs([])} />
        </Space>
      </Card>

      <Card style={{ marginTop: 12 }} title="算力自由平台训练指令（生成并复制）">
        <Text>
          提示：请将合并后的数据集目录拷贝到算力自由平台的 <Text code>/root/gpufree-data/</Text> 下，然后在根目录执行如下命令行。
        </Text>

        <Divider />

        <Radio.Group value={modelType} onChange={(e) => setModelType(e.target.value)} style={{ marginBottom: 12 }}>
          <Radio.Button value="act">ACT</Radio.Button>
          <Radio.Button value="pi05">PI0.5 (pi05)</Radio.Button>
        </Radio.Group>

        {modelType === 'act' ? (
          <Form
            form={actForm}
            layout="vertical"
            onValuesChange={(_, allValues) => setActValues(allValues)}
          >
            <Space wrap style={{ width: '100%' }}>
              <Form.Item label="dataset.repo_id（自定义）" name="datasetRepoId" style={{ width: 320 }}>
                <Input placeholder="2.27-100 / my_dataset_act" />
              </Form.Item>
              <Form.Item label="dataset.root 子目录名（固定前缀 /root/gpufree-data/）" name="datasetDirName" style={{ width: 360 }}>
                <Input placeholder={defaultDatasetDirName} />
              </Form.Item>
              <Form.Item label="job_name" name="jobName" style={{ width: 280 }}>
                <Input placeholder="act_job_name" />
              </Form.Item>
              <Form.Item label="output_dir 子目录（固定前缀 /root/gpufree-data/lerobot/outputs/act/）" name="outputSubdir" style={{ width: 420 }}>
                <Input placeholder="outputs subdir" />
              </Form.Item>
              <Form.Item label="steps" name="steps" style={{ width: 160 }}>
                <Input />
              </Form.Item>
              <Form.Item label="batch_size" name="batchSize" style={{ width: 160 }}>
                <Input />
              </Form.Item>
              <Form.Item label="num_workers" name="numWorkers" style={{ width: 160 }}>
                <Input />
              </Form.Item>
              <Form.Item label="policy.device" name="device" style={{ width: 160 }}>
                <Select
                  options={[
                    { value: 'cuda', label: 'cuda' },
                    { value: 'cpu', label: 'cpu' },
                  ]}
                />
              </Form.Item>
            </Space>
          </Form>
        ) : (
          <Form
            form={pi05Form}
            layout="vertical"
            onValuesChange={(_, allValues) => setPi05Values(allValues)}
          >
            <Space wrap style={{ width: '100%' }}>
              <Form.Item label="dataset.repo_id（自定义）" name="datasetRepoId" style={{ width: 320 }}>
                <Input placeholder="2.27_dataset_100_pi0.5" />
              </Form.Item>
              <Form.Item label="dataset.root 子目录名（固定前缀 /root/gpufree-data/）" name="datasetDirName" style={{ width: 360 }}>
                <Input placeholder={defaultDatasetDirName} />
              </Form.Item>
              <Form.Item label="job_name" name="jobName" style={{ width: 280 }}>
                <Input placeholder="pi05_job_name" />
              </Form.Item>
              <Form.Item label="output_dir 子目录（固定前缀 /root/gpufree-data/lerobot/outputs/pi05/）" name="outputSubdir" style={{ width: 420 }}>
                <Input placeholder="outputs subdir" />
              </Form.Item>
              <Form.Item label="steps" name="steps" style={{ width: 160 }}>
                <Input />
              </Form.Item>
              <Form.Item label="batch_size" name="batchSize" style={{ width: 160 }}>
                <Input />
              </Form.Item>
              <Form.Item label="num_workers" name="numWorkers" style={{ width: 160 }}>
                <Input />
              </Form.Item>
              <Form.Item label="policy.device" name="device" style={{ width: 160 }}>
                <Select options={[{ value: 'cuda', label: 'cuda' }, { value: 'cpu', label: 'cpu' }]} />
              </Form.Item>
              <Form.Item label="policy.pretrained_path" name="pretrainedPath" style={{ width: 420 }}>
                <Input placeholder="/root/data/models/pi05_base" />
              </Form.Item>
              <Form.Item label="policy.compile_model" name="compileModel" valuePropName="checked" style={{ width: 220 }}>
                <Checkbox>启用</Checkbox>
              </Form.Item>
              <Form.Item
                label="policy.gradient_checkpointing"
                name="gradientCheckpointing"
                valuePropName="checked"
                style={{ width: 260 }}
              >
                <Checkbox>启用</Checkbox>
              </Form.Item>
              <Form.Item label="policy.dtype" name="dtype" style={{ width: 180 }}>
                <Select options={[{ value: 'bfloat16', label: 'bfloat16' }, { value: 'float32', label: 'float32' }]} />
              </Form.Item>
              <Form.Item label="policy.tokenizer_max_length" name="tokenizerMaxLength" style={{ width: 220 }}>
                <Input />
              </Form.Item>
              <Form.Item label="policy.normalization_mapping(JSON)" name="normalizationMapping" style={{ width: 520 }}>
                <Input />
              </Form.Item>
              <Form.Item label="log_freq" name="logFreq" style={{ width: 160 }}>
                <Input />
              </Form.Item>
            </Space>
          </Form>
        )}

        <Divider />

        <Space direction="vertical" style={{ width: '100%' }}>
          <Space>
            <Button type="primary" onClick={rebuildGpufreeCmd}>
              确定配置并生成指令
            </Button>
            <Button
              icon={<CopyOutlined />}
              onClick={() =>
                handleCopy(modelType === 'act' ? actCmd : pi05Cmd)
              }
            >
              复制训练指令
            </Button>
            <Text type="secondary">请粘贴到算力自由平台终端执行</Text>
          </Space>
          <Input.TextArea
            value={modelType === 'act' ? actCmd : pi05Cmd}
            rows={12}
            readOnly
          />
        </Space>
      </Card>
    </div>
  );
}

export default DatasetMerge;

