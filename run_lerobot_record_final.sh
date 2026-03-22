#!/bin/bash
# 1. 强制PyTorch仅使用2G显存（适配4060）
python -c "
import torch
torch.cuda.set_per_process_memory_fraction(0.25, 0)  # 仅用25%显存（2G）
torch.cuda.empty_cache()
torch.cuda.reset_peak_memory_stats()
"

# 2. 执行录制命令（强制CPU，彻底规避GPU问题）
export CUDA_VISIBLE_DEVICES=""
lerobot-record   --robot.type=so100_follower   --robot.port=/dev/ttyACM0   --robot.cameras="{ front: {type: opencv, index_or_path: 2, width: 640, height: 480, fps: 30, fourcc: 'MJPG'},   side: {type: opencv, index_or_path: 4, width: 640, height: 480, fps: 30, fourcc: 'MJPG'}}"   --robot.id=my_awesome_follower_arm   --display_data=false   --dataset.repo_id=anno/eval_test_pi05-2.26   --dataset.single_task="Put lego brick into the transparent box"   --dataset.push_to_hub=false   --policy.type=pi05   --policy.pretrained_path=outputs/train/2.24_dataset_test_pi05/checkpoints/last/pretrained_model   --policy.device=cpu
