#!/bin/bash

# 清除 Jupyter Notebook 输出内容的脚本
# 使用方法: ./clear_notebook.sh [notebook_file]
# 如果不指定文件，默认处理 tax_tool.ipynb

set -e  # 遇到错误立即退出

# 默认 notebook 文件
DEFAULT_NOTEBOOK="tax_tool.ipynb"

# 检查参数
if [ $# -eq 0 ]; then
    NOTEBOOK_FILE="$DEFAULT_NOTEBOOK"
    echo "未指定 notebook 文件，使用默认文件: $NOTEBOOK_FILE"
else
    NOTEBOOK_FILE="$1"
fi

# 检查文件是否存在
if [ ! -f "$NOTEBOOK_FILE" ]; then
    echo "错误: 文件 '$NOTEBOOK_FILE' 不存在"
    exit 1
fi

# 检查文件是否是 .ipynb 文件
if [[ "$NOTEBOOK_FILE" != *.ipynb ]]; then
    echo "错误: '$NOTEBOOK_FILE' 不是有效的 .ipynb 文件"
    exit 1
fi

echo "正在清除 notebook 输出: $NOTEBOOK_FILE"

# 尝试使用 python -m nbconvert 清除输出
if python -m nbconvert --clear-output --inplace "$NOTEBOOK_FILE" 2>/dev/null; then
    echo "✅ 成功清除 $NOTEBOOK_FILE 的所有输出内容"
elif command -v jupyter >/dev/null 2>&1 && jupyter nbconvert --clear-output --inplace "$NOTEBOOK_FILE" 2>/dev/null; then
    echo "✅ 使用 jupyter nbconvert 成功清除 $NOTEBOOK_FILE 的所有输出内容"
else
    echo "❌ 错误: 需要安装 nbconvert"
    echo ""
    echo "请运行以下命令之一安装 nbconvert:"
    echo "  pip install nbconvert"
    echo "  或"
    echo "  uv add --dev nbconvert"
    echo ""
    exit 1
fi

echo "完成！"