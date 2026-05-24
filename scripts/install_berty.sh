#!/bin/bash
# ============================================
# FoxGrow Berty Daemon 安装和启动脚本
# ============================================
#
# 用途：在本地安装 Berty daemon 并启动为后台服务
# 支持：macOS / Linux
#
# 用法：
#   ./install_berty.sh install    # 安装 Berty
#   ./install_berty.sh start      # 启动 daemon
#   ./install_berty.sh stop       # 停止 daemon
#   ./install_berty.sh status     # 查看状态
# ============================================

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FOXGROW_HOME="${HOME}/.foxgrow"
BERTY_HOME="${HOME}/.berty"
BERTY_DAEMON="${FOXGROW_HOME}/berty"
BERTY_VERSION="v2.465.1"  # Latest stable

# 颜色输出
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

log_info()  { echo -e "${GREEN}[INFO]${NC} $1"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC} $1"; }
log_error() { echo -e "${RED}[ERROR]${NC} $1"; }
log_step()  { echo -e "${BLUE}[STEP]${NC} $1"; }

detect_platform() {
    case "$(uname -s)" in
        Darwin)  echo "darwin" ;;
        Linux)   echo "linux" ;;
        *)       echo "unsupported" ;;
    esac
}

detect_arch() {
    case "$(uname -m)" in
        x86_64|amd64) echo "amd64" ;;
        arm64|aarch64) echo "arm64" ;;
        *) echo "unsupported" ;;
    esac
}

# -- install: 下载并安装 Berty daemon --

install_berty() {
    log_step "安装 Berty daemon..."

    PLATFORM=$(detect_platform)
    ARCH=$(detect_arch)

    if [ "$PLATFORM" = "unsupported" ] || [ "$ARCH" = "unsupported" ]; then
        log_error "不支持的平台: $(uname -s) / $(uname -m)"
        exit 1
    fi

    # 创建目录
    mkdir -p "${FOXGROW_HOME}"
    mkdir -p "${BERTY_HOME}"

    # 检查是否已安装
    if [ -f "${BERTY_DAEMON}" ]; then
        INSTALLED_VER=$("${BERTY_DAEMON}" version 2>/dev/null | head -1 || echo "unknown")
        log_info "已安装 Berty: ${INSTALLED_VER}"
        read -p "重新安装? (y/n) " -n 1 -r
        echo
        if [[ ! $REPLY =~ ^[Yy]$ ]]; then
            return 0
        fi
    fi

    # 下载 Berty
    # 注意: Berty 的下载 URL 需要确认具体版本
    # 官方发布: https://github.com/berty/berty/releases
    BERTY_URL="https://github.com/berty/berty/releases/download/${BERTY_VERSION}/berty_${PLATFORM}_${ARCH}.tar.gz"

    log_info "下载 Berty ${BERTY_VERSION} ..."
    log_info "URL: ${BERTY_URL}"

    TMP_DIR=$(mktemp -d)
    cd "${TMP_DIR}"

    if curl -fSL "${BERTY_URL}" -o berty.tar.gz; then
        tar xzf berty.tar.gz
        cp berty "${BERTY_DAEMON}"
        chmod +x "${BERTY_DAEMON}"
        log_info "Berty 安装完成: ${BERTY_DAEMON}"
    else
        log_warn "从 GitHub 下载失败，尝试使用 go install..."

        if command -v go &>/dev/null; then
            log_info "通过 go install 安装..."
            cd "${TMP_DIR}"
            git clone https://github.com/berty/berty.git
            cd berty/go
            go build -o "${BERTY_DAEMON}" ./cmd/berty
            chmod +x "${BERTY_DAEMON}"
            log_info "Berty 编译安装完成"
        else
            log_error "无法安装 Berty: 下载失败且 Go 未安装"
            log_info "请手动安装: https://github.com/berty/berty"
            exit 1
        fi
    fi

    rm -rf "${TMP_DIR}"

    # 验证安装
    if "${BERTY_DAEMON}" version 2>/dev/null; then
        log_info "Berty 安装验证成功"
    else
        log_warn "Berty 版本命令返回异常，但二进制文件已就位"
    fi
}

# -- start: 启动 Berty daemon 为后台进程 --

start_berty() {
    log_step "启动 Berty daemon..."

    if [ ! -f "${BERTY_DAEMON}" ]; then
        log_error "Berty 未安装，请先运行: $0 install"
        exit 1
    fi

    # 检查是否已运行
    if pgrep -f "berty daemon" > /dev/null; then
        log_info "Berty daemon 已在运行"
        return 0
    fi

    # 创建日志目录
    mkdir -p "${BERTY_HOME}/logs"

    # 启动 Berty daemon
    # 参数说明:
    #   -store.dir: 数据存储目录
    #   -p2p.mdns: 启用 mDNS 局域网发现
    #   -p2p.bootstrap: Bootstrap 节点列表
    nohup "${BERTY_DAEMON}" daemon \
        -store.dir "${BERTY_HOME}" \
        -node.listeners "/ip4/0.0.0.0/tcp/0/grpcws" \
        -p2p.mdns=true \
        -p2p.bootstrap "/dnsaddr/bootstrap.berty.io" \
        > "${BERTY_HOME}/logs/daemon.log" 2>&1 &

    BERTY_PID=$!
    echo "${BERTY_PID}" > "${BERTY_HOME}/berty.pid"

    # 等待启动
    sleep 2

    if pgrep -f "berty daemon" > /dev/null; then
        log_info "Berty daemon 已启动 (PID: ${BERTY_PID})"
        log_info "gRPC 端口: 9091"
        log_info "日志文件: ${BERTY_HOME}/logs/daemon.log"
    else
        log_error "Berty daemon 启动失败，请检查日志"
        cat "${BERTY_HOME}/logs/daemon.log" | tail -20
        exit 1
    fi
}

# -- stop: 停止 Berty daemon --

stop_berty() {
    log_step "停止 Berty daemon..."

    if [ -f "${BERTY_HOME}/berty.pid" ]; then
        PID=$(cat "${BERTY_HOME}/berty.pid")
        if kill "${PID}" 2>/dev/null; then
            log_info "Berty daemon 已停止 (PID: ${PID})"
            rm -f "${BERTY_HOME}/berty.pid"
        else
            log_warn "进程 ${PID} 不存在"
        fi
    else
        # 强制查找并终止
        pkill -f "berty daemon" && log_info "Berty daemon 已停止" || log_warn "未找到运行中的 Berty daemon"
    fi
}

# -- status: 查看 Berty daemon 状态 --

status_berty() {
    log_step "Berty daemon 状态"

    # 进程检查
    if pgrep -f "berty daemon" > /dev/null; then
        PID=$(pgrep -f "berty daemon" | head -1)
        echo -e "  状态: ${GREEN}运行中${NC} (PID: ${PID})"

        # 端口检查
        if command -v lsof >/dev/null; then
            GRPC_PORT=$(lsof -i :9091 -sTCP:LISTEN 2>/dev/null | wc -l)
            if [ "${GRPC_PORT}" -gt 0 ]; then
                echo -e "  gRPC: ${GREEN}9091 端口已监听${NC}"
            fi
        fi
    else
        echo -e "  状态: ${RED}未运行${NC}"
    fi

    # 安装检查
    if [ -f "${BERTY_DAEMON}" ]; then
        echo "  二进制: ${BERTY_DAEMON}"
        "${BERTY_DAEMON}" version 2>/dev/null | head -1 || echo "  (无法读取版本)"
    else
        echo -e "  安装: ${YELLOW}未安装${NC}"
    fi

    # 数据目录
    if [ -d "${BERTY_HOME}" ]; then
        STORE_SIZE=$(du -sh "${BERTY_HOME}" 2>/dev/null | cut -f1)
        echo "  数据目录: ${BERTY_HOME} (${STORE_SIZE})"
    fi
}

# -- 入口 --

case "${1:-}" in
    install)
        install_berty
        ;;
    start)
        start_berty
        ;;
    stop)
        stop_berty
        ;;
    status)
        status_berty
        ;;
    restart)
        stop_berty
        sleep 1
        start_berty
        ;;
    *)
        echo "用法: $0 {install|start|stop|status|restart}"
        echo ""
        echo "  install  安装 Berty daemon"
        echo "  start    启动 Berty daemon"
        echo "  stop     停止 Berty daemon"
        echo "  status   查看 Berty daemon 状态"
        echo "  restart  重启 Berty daemon"
        exit 1
        ;;
esac