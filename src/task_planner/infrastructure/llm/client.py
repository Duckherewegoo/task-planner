"""client.py — AsyncOpenAI 客户端单例 + 并发信号量

⚠️ 关于 loop 绑定：
   本文件里的 AsyncOpenAI / asyncio.Lock / asyncio.Semaphore 都绑定
   创建时的 event loop。Python 3.10+ 的这些对象在首次 await 时
   绑定 loop，跨 loop 复用抛 RuntimeError 或 "Event loop is closed"。

   生产"单 loop 常驻"没问题；但以下场景会出问题：
     - pytest-asyncio（每用例新 loop）
     - app.py 里 asyncio.run(init_db())（模块级创建+销毁 loop）
     - 任何"进程内创建多个 loop"的场景

   本文件用"按 loop 缓存"策略——检测到当前 loop 与缓存的 loop
   不同时，重新创建。旧对象绑定的 loop 已死，无法显式 await 关闭，
   连接池只能随 GC 回收（可能留 ResourceWarning）。这是该策略的已知
   代价，不是已解决的问题：测试侧靠 autouse fixture 调
   aclose_llm_client() 在同 loop 内关闭来规避。

✅ 关于 aclose（已迁移 FastAPI/ASGI）：
   项目已迁 Dash(backend="fastapi")，app.py 的 shutdown 事件里
   await aclose_llm_client() 已挂上，进程退出时连接池会被正确关闭。
   atexit 不再是清理路径，仅在 shutdown 未执行时给出一条提示。

⚠️ 关于 app.py 的 loop 炸弹：
   app.py 已移除模块级 asyncio.run(init_db())，改为 FastAPI startup
   事件里初始化，不再有"模块 import 创建 loop A 跑完即销毁"的问题。
   按 loop 缓存策略仍然保留作为防御层。
"""

import asyncio
import atexit
import sys

from openai import AsyncOpenAI

from task_planner.infrastructure.cog import hub as _hub
from task_planner.infrastructure.logger_setup import get_logger

logger = get_logger(__name__)


# ═══════════════════════════════════════════════════════════════════
# 按 loop 缓存的状态
# ═══════════════════════════════════════════════════════════════════
# 每个 asyncio 对象都记录"值 + 绑定它的 loop"。
# 访问时检测 loop 变化——变了就重建。
_client: AsyncOpenAI | None = None
_client_loop: asyncio.AbstractEventLoop | None = None

_client_lock: asyncio.Lock | None = None
_client_lock_loop: asyncio.AbstractEventLoop | None = None

_semaphore: asyncio.Semaphore | None = None
_semaphore_loop: asyncio.AbstractEventLoop | None = None


def _get_client_lock() -> asyncio.Lock:
    """获取绑定当前 loop 的 client lock（loop 变化时重建）。"""
    global _client_lock, _client_lock_loop
    loop = asyncio.get_running_loop()
    if _client_lock is None or _client_lock_loop is not loop:
        _client_lock = asyncio.Lock()
        _client_lock_loop = loop
    return _client_lock


def get_semaphore() -> asyncio.Semaphore:
    """
    获取绑定当前 loop 的并发信号量（loop 变化时重建）。
    由 llm/api.py 和 llm/core.py 共用。

    ⚠️ 语义：并发上限是"每 loop 独立"的——不同 loop 不共享同一
       Semaphore。生产单 loop 场景下等价于全局上限。
    """
    global _semaphore, _semaphore_loop
    loop = asyncio.get_running_loop()
    if _semaphore is None or _semaphore_loop is not loop:
        _semaphore = asyncio.Semaphore(_hub.dev.LLM_MAX_CONCURRENT)
        _semaphore_loop = loop
    return _semaphore


async def get_llm_client() -> AsyncOpenAI | None:
    """
    异步懒加载 AsyncOpenAI 客户端（协程安全 + loop 感知）。

    行为：
      - 首次调用时创建；同 loop 内后续调用直接返回缓存
      - 检测到 loop 变化时重建（旧实例不显式关闭——它的 loop 已死，
        无法 await aclose；连接池随 GC 回收，可能留 ResourceWarning）
      - USE_MOCK_LLM 或无 API key 时返回 None
    """
    global _client, _client_loop

    loop = asyncio.get_running_loop()

    # 快路径：同 loop 且已创建 → 直接返回
    if _client is not None and _client_loop is loop:
        return _client

    async with _get_client_lock():
        # double-check（锁内重新确认）
        if _client is not None and _client_loop is loop:
            return _client

        # loop 变了——旧 _client 无法显式关闭（loop 已死），
        # 覆盖前记一条 warning，让运维知道有连接池会泄漏。
        if _client is not None and _client_loop is not loop:
            logger.warning(
                "[LLMClient] 检测到 event loop 变化——旧 client 无法显式关闭，"
                "连接池将随 GC 回收（可能留 ResourceWarning）"
            )
            _client = None
            _client_loop = None

        if _hub.dev.USE_MOCK_LLM or not _hub.dev.DASHSCOPE_API_KEY:
            logger.info("[LLMClient] 启用 Mock 模式")
            return None

        try:
            base_url = (
                _hub.dev.DASHSCOPE_BASE_URL or "https://dashscope.aliyuncs.com/compatible-mode/v1"
            )
            # 函数内 import httpx——只在真实调用时才需要它，
            # 不在模块级强依赖（与 openai 的 import 时机对齐）。
            import httpx

            timeout = httpx.Timeout(_hub.dev.LLM_TIMEOUT, connect=5.0)
            http_client = httpx.AsyncClient(
                timeout=timeout,
                limits=httpx.Limits(max_connections=_hub.dev.LLM_MAX_CONCURRENT * 2),
            )
            _client = AsyncOpenAI(
                api_key=_hub.dev.DASHSCOPE_API_KEY,
                base_url=base_url,
                http_client=http_client,
            )
            _client_loop = loop
            logger.info(
                "[LLMClient] AsyncOpenAI 客户端就绪 (base=%s, max_conn=%d)",
                base_url,
                _hub.dev.LLM_MAX_CONCURRENT,
            )
        except ImportError:
            # openai 在模块顶层已导入，能走到这里的只可能是 httpx
            logger.error("[LLMClient] httpx 未安装: pip install httpx")
            return None
        except Exception:
            # 构造失败时 http_client 可能已建好，先关掉再上抛
            if "http_client" in locals():
                try:
                    await http_client.aclose()
                except Exception as e:
                    logger.warning("[LLMClient] 清理未接管的 http_client 失败: %s", e)
            raise

    return _client


async def aclose_llm_client() -> None:
    """
    显式关闭 LLM 客户端及其连接池。

    ✅ 已在 app.py 的 FastAPI shutdown 事件中 await 调用。
    也用于测试的 autouse fixture 避免跨 loop 泄漏。
    """
    global _client, _client_loop
    if _client is None:
        return
    try:
        # AsyncOpenAI.close() 会 aclose 内部 http_client
        await _client.close()
        logger.info("[LLMClient] 客户端已关闭")
    except Exception as e:
        # 常见失败：loop 已死 → RuntimeError；连接池已关 → 幂等忽略
        logger.warning("[LLMClient] 关闭失败（可能 loop 已死）: %s", e)
    finally:
        _client = None
        _client_loop = None


# ═══════════════════════════════════════════════════════════════════
# atexit 兜底
# ═══════════════════════════════════════════════════════════════════
def _atexit_close() -> None:
    """
    进程退出时仅给出提示，不再尝试关闭。

    atexit 是同步上下文，无法 await；原来用 asyncio.run() 开一个临时
    loop 去 await aclose_llm_client()，但 _client 绑定的是 uvicorn 那条
    已死的 loop，在新 loop 里 close() 必然抛 "Event loop is closed"——
    关不掉，还每次退出都留一条假 warning 和一个 ResourceWarning。

    正常路径下 FastAPI shutdown 已 await 关闭，atexit 时 _client 应为
    None；若非 None，说明 shutdown 没跑或中途失败，此时记一条 warning
    即可，不做徒劳的关闭尝试。
    """
    global _client, _client_loop
    if _client is None:
        return
    logger.warning(
        "[LLMClient] 进程退出时仍有未关闭的客户端——shutdown 钩子可能未执行，"
        "连接池将随 GC 回收"
    )
    # 只断引用，避免在 GC 时再被 atexit 二次触碰
    _client = None
    _client_loop = None


# 挂 sys 抗 importlib.reload——与 workflow.py 同策略
if not getattr(sys, "_task_planner_llm_atexit_registered", False):
    atexit.register(_atexit_close)
    sys._task_planner_llm_atexit_registered = True


__all__ = ["get_llm_client", "get_semaphore", "aclose_llm_client"]
