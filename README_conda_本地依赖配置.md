# Conda 环境中使用本地 egl_probe / libero 的配置方法

`requirements-ubuntu.txt` 中有两个包是从 Git 安装的，你已下载到本地：

| 原 requirements 行 | 本地目录 |
|--------------------|----------|
| `egl-probe @ git+https://github.com/huggingface/egl_probe.git` | `egl_probe-master/` |
| `libero @ git+https://github.com/huggingface/lerobot-libero.git@main` | `lerobot-libero-main /lerobot-libero-main/`（注意外层目录名带空格） |

下面给出在 **conda 环境** 中只用本地源码、不访问 Git 的配置步骤。

---

## 一、前置条件

- 已创建并激活 conda 环境（如 `lerobot`）
- 系统已安装 **cmake**（egl_probe 需要编译 C++ 扩展）：
  ```bash
  sudo apt-get update
  sudo apt-get install -y cmake build-essential
  ```

---

## 二、推荐：用已改好的 requirements 一次性安装

项目里已做两处修改，便于直接用本地包：

1. **egl_probe**：`egl_probe-master/setup.py` 中的包名已从 `hf_egl_probe` 改为 `egl_probe`，这样 libero 的依赖 `egl_probe` 能被满足。
2. **requirements**：`requirements-ubuntu.txt` 里已把上述两个 Git 依赖改为本地可编辑安装（见文件中的注释和 `-e` 行）。

在项目**根目录**下执行（注意先激活 conda 环境）：

```bash
conda activate lerobot
cd /home/anno/learning/lerobot_cobot_front-main

# 一次性安装（会先装 egl_probe-master，再装 libero 及其他）
pip install -r requirements-ubuntu.txt
```

若根目录名或路径不同，请把上面的 `cd` 换成你的实际路径。

---

## 三、若目录名带空格导致报错：先改 libero 路径

libero 的外层目录名是 `lerobot-libero-main `（末尾有空格），路径里带空格有时会让 pip 解析失败。

**做法一：重命名目录（推荐）**

```bash
cd /home/anno/learning/lerobot_cobot_front-main
mv "lerobot-libero-main " lerobot-libero-main
```

然后把 `requirements-ubuntu.txt` 里 libero 那行改成无空格的路径：

```text
-e ./lerobot-libero-main/lerobot-libero-main
```

再执行：

```bash
pip install -r requirements-ubuntu.txt
```

**做法二：不改目录名，分步安装**

不改 requirements，先装两个本地包，再装其余依赖：

```bash
conda activate lerobot
cd /home/anno/learning/lerobot_cobot_front-main

# 1. 先装 egl_probe（需要 cmake）
pip install -e ./egl_probe-master

# 2. 再装 libero（路径带空格时用引号）
pip install -e "./lerobot-libero-main /lerobot-libero-main"

# 3. 从 requirements 中临时去掉 egl-probe 和 libero 两行后，安装其余依赖
# 或直接再执行一遍（已装的会跳过）：
pip install -r requirements-ubuntu.txt
```

若第 3 步仍尝试从 Git 拉取 egl-probe/libero，可复制一份 requirements，删掉这两行再 `pip install -r` 该副本。

---

## 四、仅验证这两个本地包（不装全量 requirements）

只确认 egl_probe 和 libero 在 conda 里可用：

```bash
conda activate lerobot
cd /home/anno/learning/lerobot_cobot_front-main

# 安装 egl_probe
pip install -e ./egl_probe-master

# 安装 libero（若目录已重命名为 lerobot-libero-main）
pip install -e ./lerobot-libero-main/lerobot-libero-main
# 若未重命名（目录名带空格）：
# pip install -e "./lerobot-libero-main /lerobot-libero-main"

# 验证
python -c "import egl_probe; print('egl_probe OK')"
python -c "import libero; print('libero OK')"
```

---

## 五、安装顺序说明

- **egl_probe** 必须在 **libero** 之前安装：libero 的 `pyproject.toml` 里依赖 `egl_probe`，先装好本地 egl_probe，pip 就不会再去 Git 拉。
- 当前 `requirements-ubuntu.txt` 里已把 `egl-probe` 放在 `libero` 前面，直接 `pip install -r requirements-ubuntu.txt` 即可按正确顺序安装。

---

## 六、已做的代码修改摘要

| 文件 | 修改 |
|------|------|
| `egl_probe-master/setup.py` | `name='hf_egl_probe'` → `name='egl_probe'`，以便 libero 识别依赖 |
| `requirements-ubuntu.txt` | `egl-probe @ git+...` → `-e ./egl_probe-master`；`libero @ git+...` → `-e "./lerobot-libero-main /lerobot-libero-main"` |

若你重命名了 libero 目录为 `lerobot-libero-main`（无空格），请把 requirements 里 libero 的路径改为：

```text
-e ./lerobot-libero-main/lerobot-libero-main
```

按上述步骤即可在 conda 环境中完全使用本地的 egl_probe 和 libero，无需再访问 GitHub。
