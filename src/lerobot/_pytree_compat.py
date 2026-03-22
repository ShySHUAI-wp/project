# Copyright 2024 The HuggingFace Inc. team. All rights reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""
PyTorch 2.1.x 与 2.2+ / transformers 的 pytree API 兼容层。

- PyTorch 2.1.x 仅暴露 _register_pytree_node，且签名不含 serialized_type_name。
- 新版本 transformers 使用 register_pytree_node(..., serialized_type_name=...)。

在任意会间接导入 torchvision/transformers 的入口脚本最开头执行:
  import lerobot._pytree_compat  # noqa: F401
"""

import torch

_pytree = getattr(torch.utils, "_pytree", None)
if _pytree is not None:
    if not hasattr(_pytree, "register_pytree_node") and hasattr(_pytree, "_register_pytree_node"):
        _old_register = _pytree._register_pytree_node

        def _compat_register_pytree_node(typ, flatten_fn, unflatten_fn, serialized_type_name=None, **kwargs):
            return _old_register(typ, flatten_fn, unflatten_fn)

        _pytree.register_pytree_node = _compat_register_pytree_node
