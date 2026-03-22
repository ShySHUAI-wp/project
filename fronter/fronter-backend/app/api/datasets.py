import json
import logging
import os
import re
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException

from app.models.response import ApiResponse
from app.services.command_manager import command_manager

logger = logging.getLogger(__name__)
router = APIRouter()


def _lerobot_project_root() -> Path:
    """子进程工作目录：项目根（lerobot_cobot_front-main）。"""
    env_root = os.environ.get("LEROBOT_PROJECT_ROOT", "").strip()
    if env_root and Path(env_root).is_dir():
        return Path(env_root).resolve()
    # backend 在 项目根/fronter/fronter-backend/app/api/datasets.py -> 上 4 层为项目根
    return Path(__file__).resolve().parents[4]


def _lerobot_cache_root() -> Path:
    """
    本地数据集默认缓存目录（与 lerobot 内部 HF_LEROBOT_HOME 默认一致）。
    说明：用户也可通过环境变量 HF_LEROBOT_HOME 覆盖。
    """
    env_home = os.environ.get("HF_LEROBOT_HOME", "").strip()
    if env_home:
        return Path(env_home).expanduser().resolve()
    return Path.home() / ".cache" / "huggingface" / "lerobot"


def _list_dataset_episode_dirs(dataset_name: str, parent: Path) -> List[Path]:
    """扫描 {dataset_name}/{dataset_name}_XXXXXX} episode 子目录。"""
    pattern = re.compile(rf"^{re.escape(dataset_name)}_(\d{{6}})$")
    eps: List[Path] = []
    if not parent.exists() or not parent.is_dir():
        return eps
    for p in parent.iterdir():
        if p.is_dir() and pattern.match(p.name):
            eps.append(p)
    return sorted(eps, key=lambda p: p.name)


def _dataset_layout_status(dataset_dir: Path) -> Dict[str, Any]:
    """
    识别数据集目录结构：
    - flat: dataset_dir/meta/info.json 存在（标准 v3.0 根目录）
    - nested_single: dataset_dir/{dataset_dir.name}_000000/meta/info.json 存在（录制默认的单 episode 目录，需要“压平”）
    - nested_multi: 有多个 episode 子目录（需要更复杂的处理，暂只提示）
    - invalid: 不满足以上
    """
    name = dataset_dir.name
    flat_meta = dataset_dir / "meta" / "info.json"
    if flat_meta.exists():
        return {"status": "flat", "episodes": []}

    episode_dirs = _list_dataset_episode_dirs(name, dataset_dir)
    if len(episode_dirs) == 1:
        ep = episode_dirs[0]
        if (ep / "meta" / "info.json").exists():
            return {"status": "nested_single", "episodes": [ep.name.replace(f"{name}_", "")]}
    if len(episode_dirs) > 1:
        # 多 episode：目前只提示，不自动压平
        eps = [p.name.replace(f"{name}_", "") for p in episode_dirs if (p / "meta" / "info.json").exists()]
        return {"status": "nested_multi", "episodes": eps}

    return {"status": "invalid", "episodes": []}


@router.get("/local-list")
async def list_local_datasets():
    """列出本地缓存下的数据集目录（用于“数据集合并”页面选择）。"""
    try:
        cache_root = _lerobot_cache_root()
        if not cache_root.exists():
            return ApiResponse.success(data={"root": str(cache_root), "datasets": []})

        datasets: List[Dict[str, Any]] = []
        for d in sorted(cache_root.iterdir()):
            if not d.is_dir():
                continue
            info = _dataset_layout_status(d)
            datasets.append(
                {
                    "name": d.name,
                    "path": str(d),
                    "status": info["status"],
                    "episodes": info.get("episodes", []),
                }
            )
        return ApiResponse.success(data={"root": str(cache_root), "datasets": datasets})
    except Exception as e:
        logger.exception(e)
        return ApiResponse.error(message=f"列举本地数据集失败: {str(e)}")


@router.post("/merge")
async def start_merge(request: dict):
    """
    启动“压平 + 合并”任务：
    - 可选：先将每个选中的数据集从 {repo}/{repo}_000000/* 压平到 {repo}/*（仅支持单 episode）
    - 再运行：python -m lerobot.scripts.lerobot_edit_dataset --repo_id <new> --operation.type merge --operation.repo_ids [...]
    返回 commandId，前端通过 /api/commands/output 轮询日志。
    """
    new_repo_id = (request.get("new_repo_id") or "").strip()
    repo_ids = request.get("repo_ids") or []
    flatten = bool(request.get("flatten", True))
    cache_root = Path((request.get("root") or str(_lerobot_cache_root()))).expanduser().resolve()

    if not new_repo_id:
        raise HTTPException(status_code=400, detail="缺少 new_repo_id")
    if not isinstance(repo_ids, list) or len(repo_ids) < 2:
        raise HTTPException(status_code=400, detail="repo_ids 至少选择 2 个数据集")

    # 只允许简单字符，避免注入
    safe_name_re = re.compile(r"^[A-Za-z0-9_.-]+$")
    if not safe_name_re.match(new_repo_id):
        raise HTTPException(status_code=400, detail="new_repo_id 仅允许字母数字与 _.-")
    for rid in repo_ids:
        if not isinstance(rid, str) or not safe_name_re.match(rid):
            raise HTTPException(status_code=400, detail=f"非法 repo_id: {rid!r}")

    command_id = f"ds-merge-{uuid.uuid4().hex[:8]}"
    project_root = _lerobot_project_root()

    # 通过环境变量让子进程使用同一个 cache_root（与前端列表一致）
    # 注意：command_manager 内部会再包一层 conda run，因此用 bash -c 前缀 export 最稳
    repo_ids_json = json.dumps(repo_ids, ensure_ascii=False)
    repo_ids_list_str = json.dumps(repo_ids, ensure_ascii=False)  # Python list literal (JSON list also ok)

    flatten_step = ""
    if flatten:
        # 只压平 nested_single：repo/meta 不存在且存在唯一 episode 子目录（repo_000000）时，将其内容 move 到 repo/
        # 该逻辑用 python 执行，避免不同 shell/平台行为差异。
        flatten_step = (
            "python - <<'PY'\n"
            "import json, os, re, shutil\n"
            "from pathlib import Path\n"
            "root = Path(os.environ.get('HF_LEROBOT_HOME')).expanduser().resolve()\n"
            f"repo_ids = json.loads({repo_ids_json!r})\n"
            "for rid in repo_ids:\n"
            "    ds = root / rid\n"
            "    if not ds.is_dir():\n"
            "        print(f'[flatten] skip (not found): {ds}')\n"
            "        continue\n"
            "    if (ds / 'meta' / 'info.json').exists():\n"
            "        print(f'[flatten] already flat: {rid}')\n"
            "        continue\n"
            "    # find episode dirs rid_XXXXXX\n"
            "    pat = re.compile(rf'^{re.escape(rid)}_(\\d{{6}})$')\n"
            "    eps = [p for p in ds.iterdir() if p.is_dir() and pat.match(p.name)]\n"
            "    eps = sorted(eps, key=lambda p: p.name)\n"
            "    if len(eps) != 1:\n"
            "        print(f'[flatten] skip (need single episode): {rid} eps={len(eps)}')\n"
            "        continue\n"
            "    ep = eps[0]\n"
            "    if not (ep / 'meta' / 'info.json').exists():\n"
            "        print(f'[flatten] skip (episode meta missing): {ep}')\n"
            "        continue\n"
            "    print(f'[flatten] flattening {rid}: {ep.name} -> {rid}/')\n"
            "    for item in ep.iterdir():\n"
            "        target = ds / item.name\n"
            "        if target.exists():\n"
            "            print(f'[flatten] target exists, skip: {target}')\n"
            "            continue\n"
            "        shutil.move(str(item), str(target))\n"
            "    # remove empty ep dir\n"
            "    try:\n"
            "        ep.rmdir()\n"
            "    except OSError:\n"
            "        pass\n"
            "PY\n"
        )

    merge_step = (
        "python -m lerobot.scripts.lerobot_edit_dataset "
        f"--repo_id {new_repo_id} "
        "--operation.type merge "
        f"--operation.repo_ids \"{repo_ids_list_str}\""
    )

    full_command = (
        f"export HF_LEROBOT_HOME={shlex_quote(str(cache_root))} && "
        + (flatten_step.replace("\n", "\\n") + " && " if flatten_step else "")
    )
    # 上面 flatten_step 包含 heredoc，不能用 replace(\n) 方式；因此改用多命令串拼接：
    # 重新拼一个 bash -c 脚本块。
    bash_script_lines: List[str] = [
        f"export HF_LEROBOT_HOME={shlex_quote(str(cache_root))}",
    ]
    if flatten_step:
        bash_script_lines.append(flatten_step.rstrip("\n"))
    bash_script_lines.append(merge_step)
    bash_script = "\n".join(bash_script_lines)

    # 用 bash -c 执行多行脚本，cwd 指向项目根，确保 python -m lerobot... 可 import
    command = f"bash -c {shlex_quote(bash_script)}"

    logger.info("[DATASET-MERGE] id=%s root=%s new=%s repo_ids=%s flatten=%s", command_id, cache_root, new_repo_id, repo_ids, flatten)
    try:
        cmd_process = await command_manager.start_command(command_id, command, cwd=str(project_root))
        return ApiResponse.success(
            data={
                "commandId": command_id,
                "status": "running",
                "command": command,
                "pid": cmd_process.process.pid,
                "output_repo_id": new_repo_id,
                "output_dir": str(cache_root / new_repo_id),
            }
        )
    except Exception as e:
        logger.exception(e)
        raise HTTPException(status_code=500, detail=f"启动合并失败: {str(e)}")


def shlex_quote(s: str) -> str:
    # 轻量 quote，避免引入额外依赖；与 shlex.quote 类似
    return "'" + s.replace("'", "'\"'\"'") + "'"

