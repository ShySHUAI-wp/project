#!/bin/bash
python -c "
# 第一步：初始化显存限制（4060仅用4G显存）
import torch
torch.cuda.set_per_process_memory_fraction(0.5, 0)  # 仅用50%显存（4G）
torch.cuda.empty_cache()
torch.cuda.reset_peak_memory_stats()

# 第二步：禁用HF校验+修复XPU
import huggingface_hub.utils._validators as v
v.validate_repo_id = lambda x: None
if not hasattr(torch, 'xpu'):
    class MockXPU:
        @staticmethod
        def is_available():
            return False
    torch.xpu = MockXPU()

# 第三步：设置模型分片加载（核心解决OOM）
import os
os.environ['PYTORCH_CUDNN_V8_API_ENABLED'] = '1'
os.environ['TORCH_CUDNN_V8_API_ENABLED'] = '1'

# 第四步：执行录制命令（通过Python调用，避免shell参数问题）
from lerobot.scripts.lerobot_record import main
import sys
sys.argv = [
    'lerobot-record',
    '--robot.type=so100_follower',
    '--robot.port=/dev/ttyACM0',
    '--robot.cameras={ front: {type: opencv, index_or_path: 2, width: 640, height: 480, fps: 30, fourcc: "MJPG"},   side: {type: opencv, index_or_path: 4, width: 640, height: 480, fps: 30, fourcc: "MJPG"}}',
    '--robot.id=my_awesome_follower_arm',
    '--display_data=false',
    '--dataset.repo_id=anno/eval_test_pi05-2.26',
    '--dataset.single_task="Put lego brick into the transparent box"',
    '--dataset.push_to_hub=false',
    '--policy.type=pi05',
    '--policy.pretrained_path=outputs/train/2.24_dataset_test_pi05/checkpoints/last/pretrained_model',
    '--policy.device=cuda:0',
    '--policy.gradient_checkpointing=true',
    '--policy.compile_model=false',
    '--policy.dtype=float16',  # 半精度加载（显存减半）
    '--policy.empty_cameras=1' # 减少摄像头缓存
]
main()
"
