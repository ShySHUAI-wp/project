/**
 * 训练日志轮询：仅与 trainingCommandId 绑定，与当前路由无关。
 * 在 MainLayout 中调用，保证切到其他页面仍持续拉取日志并写入 useTrainingStore。
 */

import { useEffect, useRef } from 'react';
import { useTrainingStore } from '@/stores/useTrainingStore';
import { commandApi } from '@/services/api';

const POLL_INTERVAL_MS = 1500;

export function useTrainingPolling() {
  const trainingCommandId = useTrainingStore((s) => s.trainingCommandId);
  const appendTrainingLog = useTrainingStore((s) => s.appendTrainingLog);
  const setTrainingStatus = useTrainingStore((s) => s.setTrainingStatus);
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);

  useEffect(() => {
    if (!trainingCommandId) {
      if (timerRef.current) {
        clearInterval(timerRef.current);
        timerRef.current = null;
      }
      return;
    }

    const poll = async () => {
      try {
        const currentLen = useTrainingStore.getState().trainingLogLines.length;
        const res = await commandApi.getOutput(trainingCommandId, currentLen, 2000);
        if (res.data?.code === 0 && res.data?.data?.lines?.length) {
          appendTrainingLog(res.data.data.lines);
        }
        const statusRes = await commandApi.getStatus(trainingCommandId);
        if (statusRes.data?.code === 0 && statusRes.data?.data) {
          const status = statusRes.data.data.status;
          if (status === 'completed' || status === 'failed' || status === 'stopped') {
            setTrainingStatus(status === 'completed' ? 'stopped' : 'failed');
            if (timerRef.current) {
              clearInterval(timerRef.current);
              timerRef.current = null;
            }
          }
        }
      } catch {
        // ignore
      }
    };

    poll();
    const id = setInterval(poll, POLL_INTERVAL_MS);
    timerRef.current = id;
    return () => {
      clearInterval(id);
      timerRef.current = null;
    };
  }, [trainingCommandId, appendTrainingLog, setTrainingStatus]);

  return null;
}
