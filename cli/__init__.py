"""
FoxGrow CLI 命令行工具
提供设备初始化、启动、状态查询、技能管理等命令
"""

import asyncio
import concurrent.futures
import json
import logging
import sys
from pathlib import Path
from typing import Optional

import click

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("foxgrow")


# --- 上下文 ---


class FoxGrowContext:
    """CLI 上下文，持有运行时状态"""

    def __init__(self):
        self.config = None
        self.berty_client = None
        self.identity_manager = None
        self.auth_protocol = None


def _run_async(coro):
    """安全运行异步协程，兼容交互式 shell 和测试环境。

    检测当前是否已在运行中的事件循环中（如 pytest-asyncio），
    若是则在独立线程中创建新 loop 执行，避免 RuntimeError。
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    else:
        with concurrent.futures.ThreadPoolExecutor() as pool:
            future = pool.submit(asyncio.run, coro)
            return future.result()


@click.group()
@click.version_option(version="0.1.0", prog_name="FoxGrow")
@click.pass_context
def cli(ctx):
    """FoxGrow（九尾狐智联系统）CLI 工具"""
    ctx.obj = FoxGrowContext()


# --- init 命令 ---


@cli.command()
@click.option("--name", prompt="设备名称", help="给这台设备起个名字")
@click.option(
    "--type",
    "device_type",
    default="desktop",
    type=click.Choice(["desktop", "laptop", "phone", "server"]),
    help="设备类型",
)
@click.option("--data-dir", default="~/.foxgrow", help="数据存储目录")
@click.option("--berty-host", default="127.0.0.1", help="Berty daemon 地址")
@click.option("--berty-port", default=9091, type=int, help="Berty gRPC 端口")
@click.pass_context
def init_cmd(ctx, name, device_type, data_dir, berty_host, berty_port):
    """初始化 FoxGrow 设备身份和配置"""
    click.echo(f"\n{'='*50}")
    click.echo("  FoxGrow 初始化")
    click.echo(f"{'='*50}\n")

    from foxgrow.core.config import create_default_config, save_config
    from foxgrow.core.identity import DeviceIdentityManager

    data_dir = Path(data_dir).expanduser()
    data_dir.mkdir(parents=True, exist_ok=True)

    # 创建配置
    config = create_default_config(
        device_name=name,
        device_type=device_type,
        data_dir=str(data_dir),
    )

    config_path = data_dir / "config.yaml"
    save_config(config, str(config_path))

    # 初始化身份
    identity_mgr = DeviceIdentityManager(str(data_dir))
    _run_async(
        identity_mgr.create_identity(
            device_name=name,
            device_type=device_type,
        )
    )

    ctx.obj.config = config
    ctx.obj.identity_manager = identity_mgr

    click.echo("\n✓ 初始化完成!")
    click.echo(f"  设备 ID: {identity_mgr.device_id}")
    click.echo(f"  设备名称: {name}")
    click.echo(f"  配置文件: {config_path}")
    click.echo(f"  数据目录: {data_dir}")
    click.echo("\n下一步: foxgrow start --bert")


# --- start 命令 ---


@cli.command()
@click.option("--bert", "start_berty", is_flag=True, help="同时启动 Berty daemon")
@click.option("--config", "config_path", default="~/.foxgrow/config.yaml", help="配置文件路径")
@click.pass_context
def start_cmd(ctx, start_berty, config_path):
    """启动 FoxGrow"""
    click.echo("启动 FoxGrow...")

    from foxgrow.core.config import load_config

    config_path = Path(config_path).expanduser()

    if not config_path.exists():
        click.echo(f"错误: 配置文件不存在: {config_path}")
        click.echo("请先运行: foxgrow init")
        sys.exit(1)

    config = load_config(str(config_path))
    ctx.obj.config = config

    # 启动 Berty daemon
    if start_berty:
        click.echo("正在启动 Berty daemon...")
        # TODO: 实际启动 berty daemon 进程
        click.echo("  (Berty daemon 启动由外部管理)")

    # 连接 Berty
    from foxgrow.core.berty_client import BertyGRPCClient

    berty = BertyGRPCClient(
        host=config.network.berty_daemon_host,
        port=config.network.berty_grpc_port,
    )

    connected = _run_async(berty.connect())
    if connected:
        click.echo(
            f"✓ 已连接到 Berty daemon ({config.network.berty_daemon_host}:{config.network.berty_grpc_port})"
        )
        ctx.obj.berty_client = berty
    else:
        click.echo("✗ 无法连接到 Berty daemon")
        click.echo("  请确保 berty daemon 已启动: berty daemon -store.dir ~/.berty")
        sys.exit(1)

    click.echo(f"\nFoxGrow 运行中 (设备: {config.device.device_name})")
    click.echo("按 Ctrl+C 停止")


# --- status 命令 ---


@cli.command()
@click.option("--config", "config_path", default="~/.foxgrow/config.yaml")
@click.pass_context
def status_cmd(ctx, config_path):
    """查看 FoxGrow 运行状态"""
    config_path = Path(config_path).expanduser()

    click.echo(f"\n{'='*40}")
    click.echo("  FoxGrow 状态")
    click.echo(f"{'='*40}")

    if config_path.exists():
        from foxgrow.core.config import load_config

        config = load_config(str(config_path))

        click.echo("\n设备信息:")
        click.echo(f"  ID:       {config.device.device_id}")
        click.echo(f"  名称:     {config.device.device_name}")
        click.echo(f"  类型:     {config.device.device_type}")

        if config.device.berty_account_id:
            click.echo(f"  Berty:    {config.device.berty_account_id[:16]}...")

        click.echo("\nBerty daemon:")
        click.echo(
            f"  地址:     {config.network.berty_daemon_host}:{config.network.berty_grpc_port}"
        )

        # 尝试连接测试
        from foxgrow.core.berty_client import BertyGRPCClient

        berty = BertyGRPCClient(
            host=config.network.berty_daemon_host,
            port=config.network.berty_grpc_port,
            timeout=3.0,
        )
        connected = _run_async(berty.connect())
        if connected:
            click.echo("  状态:     ✓ 在线")
            _run_async(berty.disconnect())
        else:
            click.echo("  状态:     ✗ 离线")

    else:
        click.echo("\n  未初始化，请运行: foxgrow init")


# --- 文件传输 ---


@cli.command()
@click.argument("file_path")
@click.option("--to", "target_device", required=True, help="目标设备 ID")
@click.option("--config", "config_path", default="~/.foxgrow/config.yaml")
def send_file(file_path, target_device, config_path):
    """通过 IPFS 发送文件到目标设备"""
    from foxgrow.core.berty_client import BertyGRPCClient
    from foxgrow.core.config import load_config

    file_path = Path(file_path)
    if not file_path.exists():
        click.echo(f"错误: 文件不存在: {file_path}")
        sys.exit(1)

    config = load_config(str(Path(config_path).expanduser()))
    berty = BertyGRPCClient(
        host=config.network.berty_daemon_host,
        port=config.network.berty_grpc_port,
    )

    click.echo(f"上传文件: {file_path.name} ({file_path.stat().st_size} bytes)")

    connected = _run_async(berty.connect())
    if not connected:
        click.echo("错误: 无法连接到 Berty daemon")
        sys.exit(1)

    cid = _run_async(berty.upload_file_ipfs(str(file_path)))
    if cid:
        msg_id = _run_async(berty.send_file_message(target_device, str(file_path)))
        click.echo("✓ 文件已发送")
        click.echo(f"  CID: {cid}")
        click.echo(f"  消息 ID: {msg_id}")
    else:
        click.echo("✗ 文件发送失败")

    _run_async(berty.disconnect())


# --- 授权 ---


@cli.group()
def auth():
    """授权管理命令"""
    pass


@auth.command("list")
@click.option("--config", "config_path", default="~/.foxgrow/config.yaml")
def auth_list(config_path):
    """列出活跃的授权"""
    click.echo("活跃授权列表")
    click.echo("(需要运行中的 FoxGrow 实例)")


@auth.command("revoke")
@click.argument("token_id")
def auth_revoke(token_id):
    """撤销指定授权"""
    click.echo(f"撤销授权: {token_id}")


# --- 技能管理 ---


@cli.group()
def skill():
    """技能管理命令"""
    pass


@skill.command("list")
@click.option("--config", "config_path", default="~/.foxgrow/config.yaml")
@click.option("--category", default=None, help="按分类过滤")
@click.option("--tag", multiple=True, help="按标签过滤")
def skill_list(config_path, category, tag):
    """列出已注册技能"""
    from pathlib import Path

    from agent.skill_registry import SkillRegistry, create_default_skills

    data_dir = Path(config_path).expanduser().parent
    registry = SkillRegistry(str(data_dir))

    list(tag) if tag else None
    results = registry.search(include_private=True)

    if not results:
        click.echo("没有已注册的技能。运行 foxgrow init 注册默认技能。")
        return

    click.echo(f"\n{'='*60}")
    click.echo(f"  已注册技能 ({len(results)} 个)")
    click.echo(f"{'='*60}\n")

    for meta in results:
        click.echo(f"  {meta.name}  v{meta.version}")
        click.echo(f"    描述: {meta.description}")
        click.echo(f"    分类: {meta.category.value} | 访问: {meta.access.value}")
        click.echo(f"    标签: {', '.join(meta.tags) if meta.tags else '无'}")
        click.echo(f"    ID: {meta.skill_id}")
        click.echo()


@skill.command("register")
@click.argument("name")
@click.option("--description", default="", help="技能描述")
@click.option("--version", default="1.0.0", help="版本号")
@click.option(
    "--access",
    default="private",
    type=click.Choice(["private", "trusted", "discoverable", "public"]),
)
@click.option("--tag", multiple=True, help="标签")
@click.option("--config", "config_path", default="~/.foxgrow/config.yaml")
def skill_register(name, description, version, access, tag, config_path):
    """注册新技能（占位，需 Python SDK）"""
    click.echo(f"技能注册 (SDK 模式): {name}")
    click.echo(f"  描述: {description}")
    click.echo(f"  版本: {version}")
    click.echo(f"  访问: {access}")
    click.echo(f"  标签: {', '.join(tag) if tag else '无'}")
    click.echo("\n通过 Python SDK 注册:")
    click.echo("  from agent.skill_registry import SkillRegistry")
    click.echo(f"  registry.register(name='{name}', handler=my_function, ...)")


# --- 企业设备管理 ---


@cli.group()
def device():
    """设备管理命令"""
    pass


@device.command("list")
def device_list():
    """列出已知设备"""
    click.echo("\n已知设备")
    click.echo("(需要运行中的 FoxGrow 实例)")
    click.echo("通过 Berty 发现频道自动发现设备")


@device.command("groups")
def device_groups():
    """列设备组"""
    click.echo("\n设备编组")
    click.echo("(需要运行中的 FoxGrow 实例)")
    click.echo("\n使用以下命令管理设备组:")
    click.echo("  foxgrow device group-create <name>")
    click.echo("  foxgrow device group-add <group> <device>")


@device.command("group-create")
@click.argument("name")
@click.option("--description", default="")
def device_group_create(name, description):
    """创建设编组"""
    click.echo(f"创建设编组: {name}")
    click.echo(f"描述: {description}")
    click.echo("(需要运行中的 FoxGrow 实例)")


# --- 进化学习 ---


@cli.group()
def learn():
    """学习与自适应命令"""
    pass


@learn.command("patterns")
@click.option("--config", "config_path", default="~/.foxgrow/config.yaml")
def learn_patterns(config_path):
    """查看已习得的行为模式"""
    from pathlib import Path

    from foxgrow.evolution import PatternLearner

    data_dir = Path(config_path).expanduser().parent
    learner = PatternLearner(str(data_dir))
    learner.load()

    patterns = list(learner._patterns.values())
    if not patterns:
        click.echo("尚未习得任何行为模式。")
        click.echo("继续使用 FoxGrow，系统将自动学习您的使用习惯。")
        return

    click.echo(f"\n习得的行为模式 ({len(patterns)} 个):")
    for p in sorted(patterns, key=lambda x: x.confidence, reverse=True):
        click.echo(f"\n  模式: {' → '.join(p.action_sequence)}")
        click.echo(f"  置信度: {p.confidence:.1%} | 出现次数: {p.occurrence_count}")
        click.echo(f"  时间段: {p.time_window}")


@learn.command("predict")
@click.argument("action")
@click.option("--config", "config_path", default="~/.foxgrow/config.yaml")
def learn_predict(action, config_path):
    """预测下一步操作"""
    from pathlib import Path

    from foxgrow.evolution import PatternLearner

    data_dir = Path(config_path).expanduser().parent
    learner = PatternLearner(str(data_dir))
    learner.load()

    predictions = learner.predict_next_action(action)
    if not predictions:
        click.echo(f"对 '{action}' 没有预测数据。")
        return

    click.echo(f"\n在 '{action}' 之后最可能执行:")
    for act, prob in predictions:
        bar = "█" * int(prob * 20)
        click.echo(f"  {act:20s}  {prob:5.1%}  {bar}")


@learn.command("top")
@click.option("--config", "config_path", default="~/.foxgrow/config.yaml")
@click.option("--limit", default=10, type=int)
def learn_top(config_path, limit):
    """查看最频繁的操作"""
    from pathlib import Path

    from foxgrow.evolution import PatternLearner

    data_dir = Path(config_path).expanduser().parent
    learner = PatternLearner(str(data_dir))
    learner.load()

    top = learner.get_top_actions(limit)
    if not top:
        click.echo("暂无操作记录。")
        return

    click.echo(f"\n最频繁的 {limit} 个操作:")
    for action, count in top:
        click.echo(f"  {action:30s}  {count} 次")


if __name__ == "__main__":
    cli()
