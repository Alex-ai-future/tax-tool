# Scripts 目录

这个目录包含项目相关的工具脚本。

## clear_notebook.sh

清除 Jupyter Notebook 文件中的所有输出内容。

### 使用方法

```bash
# 清除默认的 tax_tool.ipynb
./clear_notebook.sh

# 清除指定的 notebook 文件
./clear_notebook.sh your_notebook.ipynb
```

### 依赖

需要安装 `nbconvert` 包：

```bash
pip install nbconvert
# 或
uv add --dev nbconvert
```

### 功能

- 自动清除 notebook 中的所有单元格输出
- 保留代码和 markdown 内容
- 支持命令行参数指定文件
- 包含错误检查和友好的提示信息