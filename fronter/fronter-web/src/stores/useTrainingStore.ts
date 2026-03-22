/**
 * 模型训练全局状态：与当前训练会话绑定，日志跨页面可见、切回可继续监控。
 * 所有看日志的 UI 只读此 store；轮询与「是否在训练页」解耦，由 useTrainingPolling 在布局层驱动。
 */

import { create } from 'zustand';

export type TrainingStatus = 'idle' | 'running' | 'stopped' | 'failed';

interface TrainingState {
  trainingCommandId: string | null;
  trainingLogLines: string[];
  trainingStatus: TrainingStatus;
  lastCommand: string;

  setTrainingCommandId: (id: string | null) => void;
  appendTrainingLog: (lines: string[]) => void;
  setTrainingLogLines: (lines: string[]) => void;
  setTrainingStatus: (status: TrainingStatus) => void;
  setLastCommand: (cmd: string) => void;
  resetTraining: () => void;
}

export const useTrainingStore = create<TrainingState>((set) => ({
  trainingCommandId: null,
  trainingLogLines: [],
  trainingStatus: 'idle',
  lastCommand: '',

  setTrainingCommandId: (id) => set({ trainingCommandId: id }),
  appendTrainingLog: (lines) =>
    set((state) => ({
      trainingLogLines: [...state.trainingLogLines, ...lines],
    })),
  setTrainingLogLines: (lines) => set({ trainingLogLines: lines }),
  setTrainingStatus: (status) => set({ trainingStatus: status }),
  setLastCommand: (cmd) => set({ lastCommand: cmd }),
  resetTraining: () =>
    set({
      trainingCommandId: null,
      trainingLogLines: [],
      trainingStatus: 'idle',
      lastCommand: '',
    }),
}));
