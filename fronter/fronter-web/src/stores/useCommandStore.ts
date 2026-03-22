import { create } from 'zustand';
import type { CommandStatus } from '@/types';

interface CommandState {
  // 当前执行的命令
  currentCommandId: string | null;
  commandStatus: CommandStatus;
  commandOutput: string[];

  // 当前遥操作会话 ID（用于急停/泄力，遥操启动时存在）
  teleopCommandId: string | null;

  // 当前数据采集会话 ID（用于数据采集页及倒计时期间急停/泄力，优先级与遥操一致）
  recordCommandId: string | null;

  // 机械臂控制页当前 Tab（用于仅在该页的「遥操机械臂」「数据采集」下显示急停/泄力）
  robotControlTab: string | null;

  // 数据可视化 URL
  dataUrl: string | null;

  // Actions
  setCurrentCommand: (commandId: string | null) => void;
  setCommandStatus: (status: CommandStatus) => void;
  appendOutput: (line: string) => void;
  clearOutput: () => void;
  setDataUrl: (url: string | null) => void;
  setTeleopCommandId: (commandId: string | null) => void;
  setRecordCommandId: (commandId: string | null) => void;
  setRobotControlTab: (tab: string | null) => void;
  reset: () => void;
}

export const useCommandStore = create<CommandState>((set) => ({
  // 初始状态
  currentCommandId: null,
  commandStatus: 'idle',
  commandOutput: [],
  teleopCommandId: null,
  recordCommandId: null,
  robotControlTab: null,
  dataUrl: null,

  // Actions
  setCurrentCommand: (commandId) => set({ currentCommandId: commandId }),
  setCommandStatus: (status) => set({ commandStatus: status }),
  appendOutput: (line) =>
    set((state) => ({ commandOutput: [...state.commandOutput, line] })),
  clearOutput: () => set({ commandOutput: [] }),
  setDataUrl: (url) => set({ dataUrl: url }),
  setTeleopCommandId: (commandId) => set({ teleopCommandId: commandId }),
  setRecordCommandId: (commandId) => set({ recordCommandId: commandId }),
  setRobotControlTab: (tab) => set({ robotControlTab: tab }),
  reset: () =>
    set({
      currentCommandId: null,
      commandStatus: 'idle',
      commandOutput: [],
      teleopCommandId: null,
      recordCommandId: null,
      robotControlTab: null,
      dataUrl: null,
    }),
}));
