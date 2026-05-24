#!/bin/bash
# ============================================
# FoxGrow 快速启动脚本
# 一键完成：检查依赖 → 启动 Berty → 启动 FoxGrow
# ============================================

set -e

FOXGROW_HOME="${HOME}/.foxgrow"
BERTY_HOME="${HOME}/.berty"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "${SCRIPT_DIR}")"

echo "=========================================="
echo "  FoxGrow（九尾狐）启动脚本"
echo "=========================================="

# 1. 检查 Python 环境
echo ""
echo "[1/4] 检查 Python 环境..."
if [ -d "${PROJECT_DIR}/venv" ]; then
    source "${PROJECT_DIR}/venv/bin/activate"
    echo "  ✓ 虚拟环境已激活"
else
    echo "  ⚠ 虚拟环境不存在，使用系统 Python"
fi

python_version=$(python --version 2>&1)
echo "  Python: ${python_version}"

# 2. 检查/启动 Berty
echo ""
echo "[2/4] 检查 Berty daemon..."
if [ -f "${SCRIPT_DIR}/install_berty.sh" ]; then
    if ! pgrep -f "berty daemon" > /dev/null; then
        echo "  启动 Berty daemon..."
        bash "${SCRIPT_DIR}/install_berty.sh" start
    else
        echo "  ✓ Berty daemon 已在运行"
    fi
else
    echo "  ⚠ 安装脚本不存在，跳过"
fi

# 3. 检查配置文件
echo ""
echo "[3/4] 检查配置..."
if [ ! -f "${FOXGROW_HOME}/config.yaml" ]; then
    echo "  ⚠ 配置不存在，运行初始化..."
    cd "${PROJECT_DIR}"
    python -m cli init --name "$(hostname)" --type desktop --data-dir "${FOXGROW_HOME}"
else
    echo "  ✓ 配置文件: ${FOXGROW_HOME}/config.yaml"
fi

# 4. 启动 FoxGrow
echo ""
echo "[4/4] 启动 FoxGrow..."
echo "  按 Ctrl+C 停止"
echo ""

cd "${PROJECT_DIR}"
python -m cli start --bert --config "${FOXGROW_HOME}/config.yaml"