"""
FoxGrow setup.py（setuptools 向后兼容）

从 pyproject.toml 读取配置，同时提供 setup.py 以支持旧版工具链。
"""

from pathlib import Path

from setuptools import setup

# 读取 pyproject.toml 作为 README（实际读取 README.md）
BASE_DIR = Path(__file__).resolve().parent

try:
    long_description = (BASE_DIR / "README.md").read_text(encoding="utf-8")
except FileNotFoundError:
    long_description = "FoxGrow - 分布式智能体网络节点"

# 从 pyproject.toml 提取静态元数据（与 pyproject.toml 保持同步）
setup(
    name="foxgrow",
    version="0.3.0",
    description="FoxGrow - 分布式智能体网络节点",
    long_description=long_description,
    long_description_content_type="text/markdown",
    license="MIT",
    python_requires=">=3.11",
    author="FoxGrow Team",
    url="https://github.com/foxgrow/foxgrow",
    project_urls={
        "Homepage": "https://github.com/foxgrow/foxgrow",
        "Repository": "https://github.com/foxgrow/foxgrow.git",
        "Issues": "https://github.com/foxgrow/foxgrow/issues",
    },
    keywords=["ai-agent", "distributed", "grpc", "berty"],
    classifiers=[
        "Development Status :: 3 - Alpha",
        "Intended Audience :: Developers",
        "License :: OSI Approved :: MIT License",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "Programming Language :: Python :: 3.13",
        "Topic :: Software Development :: Libraries :: Application Frameworks",
    ],
    packages=[
        "foxgrow",
        "foxgrow.core",
        "foxgrow.agent",
        "foxgrow.evolution",
        "foxgrow.enterprise",
        "foxgrow.network",
        "foxgrow.api",
        "foxgrow.cli",
        "foxgrow.daemon",
        "foxgrow.monitor",
        "foxgrow.log_manager",
    ],
    install_requires=[
        "pyyaml>=6.0",
        "cryptography>=41.0.0",
        "pydantic>=2.0.0",
        "watchdog>=4.0.0",
        "aiohttp>=3.9.0",
        "grpcio>=1.50.0",
        "grpcio-tools>=1.50.0",
        "protobuf>=3.20.0,<5.0",
        "click>=8.0.0",
        "aiofiles>=23.0.0",
        "aiosqlite>=0.19.0",
        "PyNaCl>=1.5.0",
        "colorlog>=6.0.0",
        "psutil>=5.9.0",
        "prometheus-client>=0.19.0",
    ],
    extras_require={
        "dev": [
            "pytest>=7.0",
            "pytest-asyncio>=0.21.0",
            "pytest-cov>=4.0.0",
            "pytest-timeout>=2.0",
            "ruff>=0.1.0",
            "mypy>=1.0.0",
            "black>=23.0.0",
            "isort>=5.12.0",
            "pre-commit>=3.0.0",
        ],
        "docker": [
            "docker>=7.0.0",
            "docker-compose>=1.29.0",
        ],
        "packaging": [
            "pyinstaller>=6.0.0",
            "twine>=4.0.0",
            "build>=1.0.0",
        ],
    },
    entry_points={
        "console_scripts": [
            "foxgrow=foxgrow.__main__:main",
        ],
    },
    include_package_data=True,
    zip_safe=False,
)
