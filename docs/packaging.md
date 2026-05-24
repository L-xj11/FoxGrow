# FoxGrow 打包与分发文档

> FoxGrow（九尾狐智联系统）v0.2.0 — 多平台打包发布指南

---

## 1. 项目结构概述

```
foxgrow/
├── foxgrow/              # 主包
│   ├── __main__.py       # 入口：python -m foxgrow [start|stop|status|cli]
│   ├── core/             # 核心模块（Berty gRPC 客户端、身份管理、配置、RustDesk）
│   ├── daemon/           # 守护进程（生命周期、崩溃恢复、健康检查）
│   ├── monitor/          # 监控指标（Prometheus 导出、系统/模块/Agent 指标）
│   ├── log_manager/      # 统一日志（JSON 结构化、模块分文件、轮转）
│   ├── api/              # FoxGrowAPI（对外接口）
│   ├── cli/              # CLI 交互
│   ├── agent/            # Agent 编排
│   ├── enterprise/       # 企业功能
│   └── evolution/        # 进化学习引擎
├── scripts/
│   ├── install_berty.sh  # Berty daemon 安装/启停脚本
│   └── start_foxgrow.sh  # 一键启动脚本
├── requirements.txt
├── setup.py              # 需创建（见下文）
└── MANIFEST.in           # 需创建（见下文）
```

---

## 2. Wheel 构建 → PyPI 发布

### 2.1 创建 `setup.py`

```python
# setup.py
from setuptools import setup, find_packages

with open("requirements.txt") as f:
    requirements = [line.strip() for line in f if line.strip() and not line.startswith("#")]

setup(
    name="foxgrow",
    version="0.2.0",
    description="FoxGrow - P2P communication system based on Berty + IPFS",
    author="FoxGrow Team",
    python_requires=">=3.10",
    packages=find_packages(exclude=["tests", "tests.*", "docs"]),
    include_package_data=True,
    install_requires=[
        "grpcio>=1.50.0",
        "grpcio-tools>=1.50.0",
        "protobuf>=3.20.0,<5.0",
        "click>=8.0.0",
        "pydantic>=2.0.0",
        "PyYAML>=6.0",
        "aiofiles>=23.0.0",
        "cryptography>=41.0.0",
        "PyNaCl>=1.5.0",
        "aiosqlite>=0.19.0",
    ],
    extras_require={
        "monitor": ["psutil>=5.9.0", "colorlog>=6.0.0"],
        "dev": ["pytest>=7.0", "pytest-asyncio>=0.21.0"],
    },
    entry_points={
        "console_scripts": [
            "foxgrow=foxgrow.__main__:main",
        ],
    },
    classifiers=[
        "Development Status :: 4 - Beta",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "Operating System :: POSIX :: Linux",
        "Operating System :: MacOS :: MacOS X",
    ],
)
```

### 2.2 创建 `MANIFEST.in`

```
include requirements.txt
include README.md
include LICENSE
recursive-include scripts *.sh
recursive-include docs *.md
```

### 2.3 构建与发布

```bash
# 安装构建工具
pip install build twine

# 构建 wheel
python -m build --wheel

# 输出: dist/foxgrow-0.2.0-py3-none-any.whl

# 检查包内容
python -m twine check dist/*

# 上传到 PyPI
python -m twine upload dist/foxgrow-0.2.0-py3-none-any.whl

# 上传到 Test PyPI（先行验证）
python -m twine upload --repository-url https://test.pypi.org/legacy/ dist/*

# 安装验证
pip install --index-url https://test.pypi.org/simple/ foxgrow==0.2.0
foxgrow status
```

---

## 3. Docker 镜像

### 3.1 创建 `Dockerfile`

```dockerfile
# Dockerfile
FROM python:3.12-slim-bookworm

LABEL org.opencontainers.image.title="FoxGrow"
LABEL org.opencontainers.image.description="P2P communication system based on Berty + IPFS"
LABEL org.opencontainers.image.version="0.2.0"

# 运行时依赖
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# 创建非 root 用户
RUN useradd -m -s /bin/bash foxgrow

WORKDIR /opt/foxgrow

# 安装 Python 依赖
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt psutil colorlog

# 复制代码
COPY foxgrow/ foxgrow/
COPY scripts/ scripts/
COPY setup.py .

# 安装 FoxGrow
RUN pip install -e . && \
    chmod +x scripts/*.sh

# 创建数据目录
RUN mkdir -p /home/foxgrow/.foxgrow/logs /home/foxgrow/.berty && \
    chown -R foxgrow:foxgrow /home/foxgrow /opt/foxgrow

USER foxgrow
ENV FOXGROW_HOME=/home/foxgrow/.foxgrow

EXPOSE 9090

# 默认以守护进程模式启动
ENTRYPOINT ["python", "-m", "foxgrow", "start", "--daemon", "--log-dir", "/home/foxgrow/.foxgrow/logs"]
```

### 3.2 构建与推送

```bash
# 构建镜像
docker build -t foxgrow:0.2.0 .

# 多架构构建（amd64 + arm64）
docker buildx build --platform linux/amd64,linux/arm64 \
    -t foxgrow:0.2.0 --push .

# 推送到 Docker Hub
docker tag foxgrow:0.2.0 your-org/foxgrow:0.2.0
docker tag foxgrow:0.2.0 your-org/foxgrow:latest
docker push your-org/foxgrow:0.2.0
docker push your-org/foxgrow:latest

# 推送到私有仓库
docker tag foxgrow:0.2.0 registry.example.com/foxgrow:0.2.0
docker push registry.example.com/foxgrow:0.2.0

# 运行验证
docker run --rm -p 9090:9090 foxgrow:0.2.0
```

---

## 4. macOS .app 制作

使用 `py2app` 打包为独立 macOS 应用。

### 4.1 环境准备

```bash
pip install py2app
```

### 4.2 创建 `setup_app.py`

```python
# setup_app.py — macOS .app 打包脚本
import os
from setuptools import setup

# 版本号
APP_VERSION = "0.2.0"

# 确定 Python 框架路径
PYTHON_FRAMEWORK = os.path.realpath(os.path.join(
    os.path.dirname(__file__), "venv", "bin", "python"
))

APP = ["foxgrow/__main__.py"]

DATA_FILES = [
    ("scripts", ["scripts/install_berty.sh", "scripts/start_foxgrow.sh"]),
]

OPTIONS = {
    "argv_emulation": False,
    "packages": [
        "foxgrow", "foxgrow.core", "foxgrow.daemon",
        "foxgrow.monitor", "foxgrow.log_manager",
        "grpc", "grpc.aio", "grpc.experimental",
        "pydantic", "yaml", "click",
        "cryptography", "nacl",
    ],
    "includes": [
        "foxgrow.__main__",
        "foxgrow.core.config",
        "foxgrow.core.berty_client",
        "foxgrow.core.identity",
        "foxgrow.core.auth",
        "foxgrow.core.rustdesk",
        "foxgrow.daemon",
        "foxgrow.monitor",
        "foxgrow.log_manager",
    ],
    "excludes": ["tkinter"],
    "plist": {
        "CFBundleName": "FoxGrow",
        "CFBundleDisplayName": "FoxGrow 九尾狐",
        "CFBundleIdentifier": "com.foxgrow.app",
        "CFBundleVersion": APP_VERSION,
        "CFBundleShortVersionString": APP_VERSION,
        "NSHighResolutionCapable": True,
        "LSBackgroundOnly": False,
        "LSUIElement": True,
    },
}

setup(
    app=APP,
    name="FoxGrow",
    version=APP_VERSION,
    data_files=DATA_FILES,
    options={"py2app": OPTIONS},
    setup_requires=["py2app"],
)
```

### 4.3 构建

```bash
# 创建 .app
python setup_app.py py2app

# 输出: dist/FoxGrow.app

# 验证
open dist/FoxGrow.app

# 创建 DMG 安装镜像
hdiutil create -volname "FoxGrow" \
    -srcfolder dist/FoxGrow.app \
    -ov -format UDZO \
    dist/FoxGrow-0.2.0.dmg

# 代码签名（发布 Mac App Store 或公证时需要）
codesign --deep --force --verify --verbose \
    --sign "Developer ID Application: Your Name (TEAM_ID)" \
    dist/FoxGrow.app

# 公证（macOS 10.15+ 要求）
xcrun notarytool submit dist/FoxGrow-0.2.0.dmg \
    --apple-id "your@email.com" \
    --team-id "TEAM_ID" \
    --password "@keychain:AC_PASSWORD" \
    --wait
```

---

## 5. Windows .exe 制作

使用 `PyInstaller` 打包为独立 Windows 可执行文件。

### 5.1 环境准备

```bash
pip install pyinstaller
```

### 5.2 创建 `foxgrow.spec`

```python
# foxgrow.spec — PyInstaller 打包配置
# -*- mode: python ; coding: utf-8 -*-

import os
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

block_cipher = None

# 收集 grpc 相关数据文件
grpc_datas = collect_data_files("grpc")

a = Analysis(
    ["foxgrow/__main__.py"],
    pathex=[os.path.dirname(__file__)],
    binaries=[],
    datas=grpc_datas + [
        ("scripts/install_berty.sh", "scripts"),
        ("scripts/start_foxgrow.sh", "scripts"),
    ],
    hiddenimports=[
        "foxgrow.core",
        "foxgrow.core.config",
        "foxgrow.core.berty_client",
        "foxgrow.core.identity",
        "foxgrow.core.auth",
        "foxgrow.core.rustdesk",
        "foxgrow.daemon",
        "foxgrow.monitor",
        "foxgrow.log_manager",
        "foxgrow.api",
        "foxgrow.cli",
        "foxgrow.agent",
        "foxgrow.enterprise",
        "foxgrow.evolution",
        "grpc",
        "grpc.aio",
        "grpc._cython",
        "grpc.experimental",
        "pydantic",
        "pydantic.deprecated",
        "yaml",
        "click",
        "cryptography",
        "nacl",
        "aiofiles",
        "aiosqlite",
        "psutil",
        "colorlog",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="foxgrow",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="assets/foxgrow.ico",
)
```

### 5.3 构建

```powershell
# 在 Windows PowerShell 中执行
pip install pyinstaller

# 打包为单目录
pyinstaller foxgrow.spec --clean --noconfirm

# 输出: dist/foxgrow/foxgrow.exe

# 打包为单文件
pyinstaller --onefile --name foxgrow foxgrow/__main__.py

# 输出: dist/foxgrow.exe

# 测试
.\dist\foxgrow\foxgrow.exe status

# 创建 NSIS 安装包（需安装 NSIS）
makensis foxgrow.nsi
```

### 5.4 NSIS 安装脚本（`foxgrow.nsi`）

```nsis
!define PRODUCT_NAME "FoxGrow"
!define PRODUCT_VERSION "0.2.0"
!define PRODUCT_PUBLISHER "FoxGrow Team"

Name "${PRODUCT_NAME} ${PRODUCT_VERSION}"
OutFile "FoxGrow-Setup-${PRODUCT_VERSION}.exe"
InstallDir "$PROGRAMFILES\FoxGrow"
RequestExecutionLevel admin

Section "Install"
    SetOutPath "$INSTDIR"
    File /r "dist\foxgrow\*"

    CreateShortCut "$DESKTOP\FoxGrow.lnk" "$INSTDIR\foxgrow.exe"
    CreateDirectory "$SMPROGRAMS\FoxGrow"
    CreateShortCut "$SMPROGRAMS\FoxGrow\FoxGrow.lnk" "$INSTDIR\foxgrow.exe"
SectionEnd
```

---

## 6. DEB / RPM 包

使用 `fpm` (Effing Package Management) 构建 Linux 发行包。

### 6.1 安装 fpm

```bash
# 需要 Ruby 环境
gem install fpm
```

### 6.2 准备包目录结构

```bash
PACKAGE_ROOT="/tmp/foxgrow-pkg"
rm -rf "$PACKAGE_ROOT"
mkdir -p "$PACKAGE_ROOT/opt/foxgrow"
mkdir -p "$PACKAGE_ROOT/etc/systemd/system"
mkdir -p "$PACKAGE_ROOT/usr/bin"

# 复制代码
cp -r foxgrow/ "$PACKAGE_ROOT/opt/foxgrow/"
cp -r scripts/ "$PACKAGE_ROOT/opt/foxgrow/"
cp requirements.txt setup.py "$PACKAGE_ROOT/opt/foxgrow/"

# 创建启动脚本
cat > "$PACKAGE_ROOT/usr/bin/foxgrow" << 'EOF'
#!/bin/bash
cd /opt/foxgrow
if [ -d "venv" ]; then
    source venv/bin/activate
fi
python -m foxgrow "$@"
EOF
chmod +x "$PACKAGE_ROOT/usr/bin/foxgrow"

# systemd 服务文件
cp systemd/foxgrow.service "$PACKAGE_ROOT/etc/systemd/system/"
```

### 6.3 构建 DEB

```bash
VERSION="0.2.0"
ITERATION="1"

fpm -s dir -t deb \
    -n foxgrow \
    -v "${VERSION}" \
    --iteration "${ITERATION}" \
    --architecture amd64 \
    --maintainer "FoxGrow Team <dev@foxgrow.io>" \
    --description "FoxGrow P2P communication system based on Berty + IPFS" \
    --url "https://github.com/your-org/foxgrow" \
    --license "MIT" \
    --depends "python3 >= 3.10" \
    --depends "python3-pip" \
    --depends "curl" \
    --after-install scripts/postinst.sh \
    --before-remove scripts/prerm.sh \
    -C "$PACKAGE_ROOT" \
    opt/foxgrow \
    etc/systemd/system/foxgrow.service \
    usr/bin/foxgrow

# 输出: foxgrow_0.2.0-1_amd64.deb
```

### 6.4 构建 RPM

```bash
fpm -s dir -t rpm \
    -n foxgrow \
    -v "${VERSION}" \
    --iteration "${ITERATION}" \
    --architecture x86_64 \
    --maintainer "FoxGrow Team <dev@foxgrow.io>" \
    --description "FoxGrow P2P communication system based on Berty + IPFS" \
    --depends "python3 >= 3.10" \
    --depends "python3-pip" \
    --depends "curl" \
    -C "$PACKAGE_ROOT" \
    opt/foxgrow \
    etc/systemd/system/foxgrow.service \
    usr/bin/foxgrow

# 输出: foxgrow-0.2.0-1.x86_64.rpm
```

### 6.5 安装/卸载后脚本

**scripts/postinst.sh**（DEB after-install）：

```bash
#!/bin/bash
set -e
echo "FoxGrow: 安装 Python 依赖..."
cd /opt/foxgrow
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt psutil colorlog
echo "FoxGrow 安装完成。使用 systemctl start foxgrow 启动服务。"
```

**scripts/prerm.sh**（DEB before-remove）：

```bash
#!/bin/bash
echo "FoxGrow: 停止服务..."
systemctl stop foxgrow 2>/dev/null || true
systemctl disable foxgrow 2>/dev/null || true
```

---

## 7. GPG 签名与验证

### 7.1 生成签名密钥

```bash
# 生成 GPG 密钥对
gpg --full-generate-key

# 导出公钥
gpg --armor --export dev@foxgrow.io > foxgrow-public-key.asc

# 上传到密钥服务器
gpg --keyserver keys.openpgp.org --send-keys YOUR_KEY_ID
```

### 7.2 签名发布产物

```bash
VERSION="0.2.0"

# 签名所有产物
for artifact in dist/*; do
    # 分离签名（.asc 文件）
    gpg --armor --detach-sign "${artifact}"

    # 或内嵌签名
    gpg --sign --armor "${artifact}"
done

# 生成校验和
cd dist/
sha256sum *.whl *.tar.gz *.deb *.rpm *.dmg *.exe > SHA256SUMS
gpg --armor --detach-sign SHA256SUMS
```

### 7.3 用户侧验证

```bash
# 1. 导入公钥
gpg --keyserver keys.openpgp.org --recv-keys YOUR_KEY_ID

# 2. 验证校验和签名
gpg --verify SHA256SUMS.asc SHA256SUMS

# 3. 验证文件校验和
sha256sum -c SHA256SUMS

# 4. 验证单个产物的分离签名
gpg --verify foxgrow-0.2.0-py3-none-any.whl.asc foxgrow-0.2.0-py3-none-any.whl

# 5. 一键验证（pip 安装时自动验证签名需要 GPG 配置）
pip install foxgrow==0.2.0 --require-hashes -r requirements-lock.txt
```

### 7.4 发布清单（每次发版必须产出）

| 产物 | 文件名格式 | 签名 |
|------|-----------|------|
| Wheel | `foxgrow-0.2.0-py3-none-any.whl` | `.asc` |
| 源码包 | `foxgrow-0.2.0.tar.gz` | `.asc` |
| Docker 镜像 | `foxgrow:0.2.0` | Docker Content Trust |
| macOS DMG | `FoxGrow-0.2.0.dmg` | `.asc` |
| Windows exe | `FoxGrow-Setup-0.2.0.exe` | `.asc` |
| DEB | `foxgrow_0.2.0-1_amd64.deb` | `.asc` |
| RPM | `foxgrow-0.2.0-1.x86_64.rpm` | `.asc` |
| 校验和 | `SHA256SUMS` | `.asc` |