"""
FoxGrow Web 管理后台 - FastAPI 服务

提供 REST API + 静态文件服务，让用户通过浏览器管理 P2P 设备、
传输文件、查看系统状态。

API 端点：
  GET  /api/status        - 系统状态摘要
  GET  /api/devices       - 已连接设备列表
  POST /api/devices/pair  - 发起扫码配对
  GET  /api/files         - IPFS 文件列表
  POST /api/files/upload  - 上传文件
  GET  /api/agents        - Agent 状态
  GET  /api/metrics       - 监控指标快照
  GET  /api/health        - 健康检查

静态文件：
  /static/  → web/static/ 目录
  /         → 重定向到 /static/index.html
"""

import logging
import os
import time
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


def create_app(
    api=None,
    monitor=None,
    daemon=None,
    upload_dir: str | None = None,
):
    """
    创建 FoxGrow Web FastAPI 应用

    Args:
        api: FoxGrowAPI 实例
        monitor: FoxGrowMonitor 实例
        daemon: FoxGrowDaemon 实例
        upload_dir: 文件上传临时目录

    Returns:
        FastAPI 应用实例
    """
    from fastapi import FastAPI, File, HTTPException, UploadFile
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
    from fastapi.staticfiles import StaticFiles

    app = FastAPI(
        title="FoxGrow Admin",
        description="FoxGrow（九尾狐智联系统）Web 管理后台",
        version="0.3.0",
        docs_url=None,
        redoc_url=None,
    )

    # CORS - 仅允许本地开发源
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:8765", "http://127.0.0.1:8765"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # 静态文件目录
    static_dir = Path(__file__).parent / "static"

    if upload_dir is None:
        upload_dir = str(static_dir.parent / "uploads")
    Path(upload_dir).mkdir(parents=True, exist_ok=True)

    # ========================
    # REST API 端点
    # ========================

    @app.get("/api/status")
    async def api_status():
        """系统状态摘要"""
        if api is None:
            raise HTTPException(status_code=503, detail="API not initialized")

        try:
            status = await api.get_status()
            daemon_status = None
            if daemon is not None:
                ds = daemon.status()
                daemon_status = {
                    "state": ds["state"],
                    "pid": ds["pid"],
                    "uptime_seconds": ds["uptime_seconds"],
                    "healthy": ds["healthy"],
                }

            return {
                "core": {
                    "berty_connected": status.berty_connected,
                    "identity_loaded": status.identity_loaded,
                    "rustdesk_available": status.rustdesk_available,
                },
                "agent": {
                    "agents_running": status.agents_running,
                    "skills_registered": status.skills_registered,
                },
                "network": {
                    "devices_online": status.devices_online,
                    "ipfs_available": status.ipfs_available,
                    "active_connections": status.active_connections,
                },
                "advanced": {
                    "enterprise_enabled": status.enterprise_enabled,
                    "evolution_learning": status.evolution_learning,
                },
                "daemon": daemon_status,
                "errors": status.errors,
                "timestamp": time.time(),
            }
        except Exception as e:
            logger.error(f"GET /api/status error: {e}")
            raise HTTPException(status_code=500, detail=str(e))

    @app.get("/api/devices")
    async def api_devices():
        """已连接设备列表"""
        if api is None:
            raise HTTPException(status_code=503, detail="API not initialized")

        try:
            peers = await api.get_network_peers()
            return {
                "devices": peers,
                "count": len(peers),
                "timestamp": time.time(),
            }
        except Exception as e:
            logger.error(f"GET /api/devices error: {e}")
            return {
                "devices": [],
                "count": 0,
                "timestamp": time.time(),
                "error": str(e),
            }

    @app.post("/api/devices/pair")
    async def api_devices_pair():
        """发起扫码配对"""
        if api is None:
            raise HTTPException(status_code=503, detail="API not initialized")

        try:
            session = await api.qrc_generate_session()
            return {
                "session_id": session["session_id"],
                "qr_data": session["qr_data"],
                "expires_at": session["expires_at"],
                "timestamp": time.time(),
            }
        except Exception as e:
            logger.error(f"POST /api/devices/pair error: {e}")
            raise HTTPException(status_code=500, detail=str(e))

    @app.get("/api/files")
    async def api_files():
        """IPFS 文件列表（目前返回上传目录中的文件作为演示）"""
        try:
            files = []
            up_dir = Path(upload_dir)
            if up_dir.exists():
                for fp in up_dir.iterdir():
                    if fp.is_file():
                        stat = fp.stat()
                        files.append(
                            {
                                "name": fp.name,
                                "size": stat.st_size,
                                "modified": stat.st_mtime,
                                "path": str(fp),
                                "cid": None,
                            }
                        )

            files.sort(key=lambda f: f["modified"], reverse=True)

            return {
                "files": files,
                "count": len(files),
                "ipfs_available": False,
                "timestamp": time.time(),
            }
        except Exception as e:
            logger.error(f"GET /api/files error: {e}")
            raise HTTPException(status_code=500, detail=str(e))

    @app.post("/api/files/upload")
    async def api_files_upload(file: UploadFile = File(...)):
        """上传文件到 IPFS"""
        if api is None:
            raise HTTPException(status_code=503, detail="API not initialized")

        try:
            # 保存到上传目录
            up_dir = Path(upload_dir)
            up_dir.mkdir(parents=True, exist_ok=True)
            dest_path = up_dir / Path(file.filename).name

            content = await file.read()
            dest_path.write_bytes(content)

            # 尝试上传到 IPFS（通过 api 公开方法，不直接访问私有属性）
            cid = None
            if hasattr(api, "ipfs_add_file") and callable(api.ipfs_add_file):
                try:
                    cid = await api.ipfs_add_file(str(dest_path))
                except Exception as e:
                    logger.warning(f"IPFS upload failed (file saved locally): {e}")

            return {
                "name": file.filename,
                "size": len(content),
                "path": str(dest_path),
                "cid": cid,
                "timestamp": time.time(),
            }
        except Exception as e:
            logger.error(f"POST /api/files/upload error: {e}")
            raise HTTPException(status_code=500, detail=str(e))

    @app.get("/api/agents")
    async def api_agents():
        """Agent 状态与技能列表"""
        if api is None:
            raise HTTPException(status_code=503, detail="API not initialized")

        try:
            await api.get_status()

            # Agent 列表（通过公开方法/属性访问）
            agents = []
            if hasattr(api, "get_agent_status"):
                try:
                    raw_agents = api.get_agent_status()
                    agents = [
                        {
                            "name": a.get("name", "unknown"),
                            "status": a.get("status", "unknown"),
                            "level": a.get("level", "BASIC"),
                            "capabilities": a.get("capabilities", []),
                        }
                        for a in raw_agents
                    ]
                except Exception:
                    logger.warning("Failed to retrieve agent status", exc_info=True)

            # 技能列表（通过公开方法/属性访问）
            skills = []
            if hasattr(api, "list_skills"):
                try:
                    raw_skills = api.list_skills()
                    skills = [
                        {
                            "name": s.get("name", "unknown"),
                            "description": s.get("description", ""),
                            "version": s.get("version", ""),
                            "category": s.get("category", ""),
                        }
                        for s in raw_skills
                    ]
                except Exception:
                    logger.warning("Failed to retrieve skills list", exc_info=True)

            return {
                "agents": agents,
                "agents_count": len(agents),
                "skills": skills,
                "skills_count": len(skills),
                "timestamp": time.time(),
            }
        except Exception as e:
            logger.error(f"GET /api/agents error: {e}")
            raise HTTPException(status_code=500, detail=str(e))

    @app.get("/api/metrics")
    async def api_metrics():
        """监控指标快照"""
        if monitor is None:
            raise HTTPException(status_code=503, detail="Monitor not initialized")

        try:
            snapshot = await monitor.collect_metrics()
            return snapshot.to_dict()
        except Exception as e:
            logger.error(f"GET /api/metrics error: {e}")
            raise HTTPException(status_code=500, detail=str(e))

    @app.get("/api/health")
    async def api_health():
        """健康检查"""
        if monitor is None:
            # 无监控器时用 API 状态
            if api is not None:
                try:
                    status = await api.get_status()
                    healthy = status.berty_connected
                    return {
                        "healthy": healthy,
                        "berty_connected": status.berty_connected,
                        "agents_running": status.agents_running,
                        "timestamp": time.time(),
                    }
                except Exception:
                    logger.warning("Health check via API failed", exc_info=True)
            return {
                "healthy": False,
                "message": "Monitor/API not available",
                "timestamp": time.time(),
            }

        try:
            health = await monitor.get_health_status()
            return health
        except Exception as e:
            logger.error(f"GET /api/health error: {e}")
            raise HTTPException(status_code=500, detail=str(e))

    # ========================
    # 静态文件服务
    # ========================

    @app.get("/")
    async def root():
        return RedirectResponse(url="/static/index.html")

    if static_dir.exists():
        app.mount("/static", StaticFiles(directory=str(static_dir), html=True), name="static")
    else:
        # M14: static/ 目录不存在时给出明确警告，而非静默降级
        logger.warning(
            f"Static files directory not found: {static_dir}. "
            f"Web UI will not be available. Create 'web/static/' with an index.html to enable the admin panel."
        )

    return app


async def start_web(
    api=None,
    monitor=None,
    daemon=None,
    host: str = "127.0.0.1",  # M12: 默认绑定 localhost，避免暴露到公网
    port: int = 8765,
    upload_dir: str | None = None,
):
    """
    启动 Web 管理后台服务

    Args:
        api: FoxGrowAPI 实例
        monitor: FoxGrowMonitor 实例
        daemon: FoxGrowDaemon 实例
        host: 监听地址
        port: 监听端口
        upload_dir: 文件上传目录
    """
    import uvicorn

    app = create_app(
        api=api,
        monitor=monitor,
        daemon=daemon,
        upload_dir=upload_dir,
    )

    config = uvicorn.Config(
        app=app,
        host=host,
        port=port,
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(config)

    logger.info(f"Web admin UI started at http://localhost:{port}")
    await server.serve()


__all__ = ["create_app", "start_web"]
