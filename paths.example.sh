# 复制为 paths.local.sh，填写本机绝对路径；在仓库根执行 source ./paths.local.sh。
# paths.local.sh 不入 Git；本文件仅提供通用示例，不自动创建目录或环境。

# 共享数据根目录，包含 shared_assets/ 和 Archived/eval/
export VOLLEY_DATA_ROOT="/path/to/volley_data"

# 实验临时目录
export VOLLEY_TMP_ROOT="/path/to/tmp"

# 图文文档库；仅相关文档工作需要
export VOLLEY_DOCS_ROOT="/path/to/documents"

# 创建运行环境时使用的基础 Python 可执行文件（需满足各模块的版本约束）
export VOLLEY_BASE_PYTHON="/path/to/base-env/bin/python"
