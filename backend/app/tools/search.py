"""
搜索工具
Args: 
    input: str
    backend: str
    mode: str
    fetch_full_page: bool
    max_results: int
    max_tokens_per_source: int
    loop_count: int

structured return:
    results: Iterable[{
        "title": str
        "url": str
        "content": str
    }]
    _backend: str
    answer: str
    notices: list[str]

text return:
    str
"""

import logging
from typing import Optional, Dict, Any, List, Iterable

import requests

from langchain.tools import BaseTool
from pydantic import BaseModel, Field, PrivateAttr

try:  # 将HTML转换为Markdown
    from markdownify import markdownify
except Exception:  # pragma: no cover - 可选依赖
    markdownify = None  # type: ignore

try:
    from ddgs import DDGS  # type: ignore
except Exception:  # pragma: no cover - 可选依赖
    DDGS = None  # type: ignore

try:
    from tavily import TavilyClient
except ImportError:
    TavilyClient = None

try:
    from serpapi import GoogleSearch
except ImportError:
    GoogleSearch = None

# 创建一个与当前模块同名的日志记录器，__name__会自动填充当前模块的完整路径
logger = logging.getLogger(__name__)

CHARS_PER_TOKEN = 4 # 1token = 4字符
DEFAULT_MAX_RESULTS = 5 # 默认最大搜索结果数
SUPPORTED_RETURN_MODES = {"text", "structured", "json", "dict"} # 返回格式类型
SUPPORTED_BACKENDS = { # 支持的搜索后端
    "advanced",
    "tavily",
    "serpapi",
    "duckduckgo",
}

def _limit_text(text: str, token_limit: int) -> str:
    """文本截断函数，成本控制"""
    char_limit = token_limit * CHARS_PER_TOKEN
    if len(text) <= char_limit:
        return text
    return text[:char_limit] + "... [truncated]"

def _fetch_raw_content(url: str) -> str | None:
    """抓取网页原始内容并转换为markdown，若失败则返回原始HTML"""
    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status() # 若状态码不再在200-299之间，则抛出异常
    except Exception as e:  
        logger.debug(f"获取网页内容失败{url}: {e}")
        return None

    if markdownify is not None:
        try:
            return markdownify(response.text)  
        except Exception as e:  
            logger.debug(f"Markdown转换失败{url}: {e}")
    return response.text

def _normalized_result(
    *,
    title: str,
    url: str,
    content: str,
    raw_content: str | None,
) -> Dict[str, str]:
    """结果标准化函数，将网页抓取结果统一转换为字典格式"""
    payload: Dict[str, str] = {
        "title": title or url,
        "url": url,
        "content": content or "",
    }
    if raw_content is not None:
        payload["raw_content"] = raw_content
    return payload

def _structured_payload(
    results: Iterable[Dict[str, Any]],
    *,
    _backend: str,
    answer: str | None = None,
    notices: Iterable[str] | None = None,
) -> Dict[str, Any]:
    """结构化响应函数，将搜索结果和其他信息打包成统一格式"""
    return {
        "results": list(results),
        "_backend": _backend,
        "answer": answer,
        "notices": list(notices or []),
    }

# 获取配置
from ..config import get_settings
settings = get_settings()

class ToolParameter(BaseModel):
    """工具参数定义"""
    name: str
    type: str
    description: str
    required: bool = True
    default: Any = None

class SearchTool(BaseTool):
    """
    智能混合搜索工具

    支持多种搜索引擎后端，智能选择最佳搜索源：
    1. Advanced (advanced) - 优先使用tavily，失败则顺序回退
    2. Tavily API (tavily) - 专业AI搜索，结果质量高
    3. SerpApi (serpapi) - 传统Google搜索
    4. DuckDuckGo (duckduckgo) - 快速体验
    """
    _backend: str = PrivateAttr()
    _tavily_key: str = PrivateAttr()
    _serpapi_key: str = PrivateAttr()
    _available_backends: list[str] = PrivateAttr(default_factory=list)
    _tavily_client = PrivateAttr(default=None)
    def __init__(
        self,
        _backend: str = "advanced"
    ) -> None:
        super().__init__(
            name="search",
            description=(
                "智能网页搜索引擎，支持 Tavily、SerpApi、DuckDuckGo、Advanced"
                "可返回结构化或文本化的搜索结果。"
            ),
        )
        self._backend = _backend.lower()
        self._tavily_key = settings.tavily_api_key
        self._serpapi_key = settings.serpapi_api_key

        self._available_backends: list[str] = []
        self._tavily_client = None
        self._setup_backends() # 初始化可用的搜索后端

    def _run(self, parameters: Dict[str, Any]) -> str | Dict[str, Any]:  
        """
        解析参数，执行相应的搜索工具 
        """
        query = (parameters.get("input") or parameters.get("query") or "").strip()
        if not query:
            return "错误：搜索查询不能为空"

        _backend = str(parameters.get("backend", self._backend) or "advanced").lower()
        _backend = _backend if _backend in SUPPORTED_BACKENDS else "advanced"

        mode = str(
            parameters.get("mode")
            or parameters.get("return_mode")
            or "text"
        ).lower()
        if mode not in SUPPORTED_RETURN_MODES:
            mode = "text"

        fetch_full_page = bool(parameters.get("fetch_full_page", False))
        max_results = int(parameters.get("max_results", DEFAULT_MAX_RESULTS))
        max_tokens = int(parameters.get("max_tokens_per_source", 2000))
        loop_count = int(parameters.get("loop_count", 0))

        payload = self._structured_search(
            query=query,
            _backend=_backend,
            fetch_full_page=fetch_full_page,
            max_results=max_results,
            max_tokens=max_tokens,
            loop_count=loop_count,
        )

        # 返回结构化数据
        if mode in {"structured", "json", "dict"}:
            return payload
        
        # 返回方便人类阅读的格式化文本
        return self._format_text_response(query=query, payload=payload)
    
    def get_parameters(self) -> List[ToolParameter]:
        return [
            ToolParameter(
                name="input",
                type="string",
                description="搜索查询关键词",
                required=True,
            ),
        ]

    def _setup_backends(self) -> None:
        """搜索引擎后端初始化，用于配置不同的搜索源"""
        if self._tavily_key and TavilyClient is not None:
            try:
                self._tavily_client = TavilyClient(api_key=self._tavily_key)
                self._available_backends.append("tavily")
                print("✅ Tavily 搜索引擎已初始化")
            except Exception as e:  
                print(f"⚠️ Tavily 初始化失败: {e}")
        elif self._tavily_key:
            print("⚠️ 未安装 tavily-python，无法使用 Tavily 搜索")
        else:
            print("⚠️ TAVILY_API_KEY 未设置")

        if self._serpapi_key:
            if GoogleSearch is not None:
                self._available_backends.append("serpapi")
                print("✅ SerpApi 搜索引擎已初始化")
            else:
                print("⚠️ 未安装 google-search-results，无法使用 SerpApi 搜索")
        else:
            print("⚠️ SERPAPI_API_KEY 未设置")

        if DDGS is not None:
            self._available_backends.append("duckduckgo")
            print("✅ DuckDuckGo 搜索引擎已初始化")
        else:
            print("⚠️ 未安装 ddgs，无法使用 DuckDuckGo 搜索")

        if self._backend not in SUPPORTED_BACKENDS:
            print("⚠️ 不支持的搜索后端，将使用 advanced 模式")
            self._backend = "advanced"
        elif self._backend == "tavily" and "tavily" not in self._available_backends:
            print("⚠️ Tavily 不可用，将使用 advanced 模式")
            self._backend = "advanced"
        elif self._backend == "serpapi" and "serpapi" not in self._available_backends:
            print("⚠️ SerpApi 不可用，将使用 advanced 模式")
            self._backend = "advanced"

        if self._backend == "advanced":
            if self._available_backends:
                print(
                    "🔧 Advanced模式已启用，可用后端: "
                    + ", ".join(self._available_backends)
                )
            else:
                print("⚠️ 没有可用的 Tavily/SerpApi/DuckDuckGo 搜索源，将回退到通用模式")

    def _structured_search(
        self,
        *,
        query: str,
        _backend: str,
        fetch_full_page: bool,
        max_results: int,
        max_tokens: int,
        loop_count: int,
    ) -> Dict[str, Any]:
        """结构化搜索，将搜索请求路由到指定后端"""
        target_backend = _backend

        if target_backend == "tavily":
            return self._search_tavily(
                query=query,
                fetch_full_page=fetch_full_page,
                max_results=max_results,
                max_tokens=max_tokens,
            )
        if target_backend == "serpapi":
            return self._search_serpapi(
                query=query,
                fetch_full_page=fetch_full_page,
                max_results=max_results,
                max_tokens=max_tokens,
            )
        if target_backend == "duckduckgo":
            return self._search_duckduckgo(
                query=query,
                fetch_full_page=fetch_full_page,
                max_results=max_results,
                max_tokens=max_tokens,
            )
        if target_backend == "advanced":
            return self._search_advanced(
                query=query,
                fetch_full_page=fetch_full_page,
                max_results=max_results,
                max_tokens=max_tokens,
                loop_count=loop_count,
            )

        raise ValueError(f"Unsupported search _backend: {_backend}")
    
    def _search_tavily(
        self,
        *,
        query: str,
        fetch_full_page: bool,
        max_results: int,
        max_tokens: int,
    ) -> Dict[str, Any]:
        """Tavily搜索实现"""
        if not self._tavily_client:
            message = "TAVILY_API_KEY 未配置或 tavily 未安装"
            raise RuntimeError(message)

        response = self._tavily_client.search(  
            query=query,
            max_results=max_results,
            include_raw_content=fetch_full_page,
        )

        results = []
        for item in response.get("results", [])[:max_results]:
            raw = item.get("raw_content") if fetch_full_page else item.get("content") # 若需要抓取完整网页内容，则获取raw_content，否则使用content
            if raw and fetch_full_page:
                raw = _limit_text(raw, max_tokens) # 对原始网页进行token限制
            results.append(
                _normalized_result(
                    title=item.get("title") or item.get("url", ""),
                    url=item.get("url", ""),
                    content=item.get("content") or "",
                    raw_content=raw,
                )
            )

        return _structured_payload(
            results,
            _backend="tavily",
            answer=response.get("answer"),
        )
    
    def _search_serpapi(
        self,
        *,
        query: str,
        fetch_full_page: bool,
        max_results: int,
        max_tokens: int,
    ) -> Dict[str, Any]:
        """SerpApi搜索实现"""
        if not self._serpapi_key:
            raise RuntimeError("SERPAPI_API_KEY 未配置，无法使用 SerpApi 搜索")
        if GoogleSearch is None:
            raise RuntimeError("未安装 google-search-results，无法使用 SerpApi")

        params = {
            "engine": "google",
            "q": query,
            "api_key": self._serpapi_key,
            # "gl": "cn", 指定搜索的国家和地区
            # "hl": "zh-cn", 指定搜索结果的语言偏好
            "num": max_results,
        }

        response = GoogleSearch(params).get_dict()

        answer_box = response.get("answer_box") or {}
        answer = answer_box.get("answer") or answer_box.get("snippet")

        results = []
        for item in response.get("organic_results", [])[:max_results]:
            raw_content = item.get("snippet")
            if raw_content and fetch_full_page:
                raw_content = _limit_text(raw_content, max_tokens)
            results.append(
                _normalized_result(
                    title=item.get("title") or item.get("link", ""),
                    url=item.get("link", ""),
                    content=item.get("snippet") or "",
                    raw_content=raw_content,
                )
            )

        return _structured_payload(results, _backend="serpapi", answer=answer)
    
    def _search_duckduckgo(
        self,
        *,
        query: str,
        fetch_full_page: bool,
        max_results: int,
        max_tokens: int,
    ) -> Dict[str, Any]:
        if DDGS is None:
            raise RuntimeError("未安装 ddgs，无法使用 DuckDuckGo 搜索")

        results: List[Dict[str, Any]] = []
        notices: List[str] = []

        try:
            with DDGS(timeout=10) as client: 
                search_results = client.text(query, max_results=max_results, _backend="duckduckgo")
        except Exception as e:  
            raise RuntimeError(f"DuckDuckGo 搜索失败: {e}")

        for entry in search_results:
            url = entry.get("href") or entry.get("url")
            title = entry.get("title") or url or ""
            content = entry.get("body") or entry.get("content") or ""

            if not url or not title:
                notices.append(f"忽略不完整的 DuckDuckGo 结果: {entry}")
                continue

            raw_content = content
            if fetch_full_page and url:
                fetched = _fetch_raw_content(url)
                if fetched:
                    raw_content = _limit_text(fetched, max_tokens)

            results.append(
                _normalized_result(
                    title=title,
                    url=url,
                    content=content,
                    raw_content=raw_content,
                )
            )

        return _structured_payload(results, _backend="duckduckgo", notices=notices)
    
    def _search_advanced(
        self,
        *,
        query: str,
        fetch_full_page: bool,
        max_results: int,
        max_tokens: int,
        loop_count: int,
    ) -> Dict[str, Any]:
        """组合多个搜索引擎，实现降级搜索"""
        notices: List[str] = []
        aggregated: List[Dict[str, Any]] = []
        answer: str | None = None
        backend_used = "advanced"

        if self._tavily_client:
            try:
                tavily_payload = self._search_tavily(
                    query=query,
                    fetch_full_page=fetch_full_page,
                    max_results=max_results,
                    max_tokens=max_tokens,
                )
                if tavily_payload["results"]:
                    return tavily_payload
                notices.append("⚠️ Tavily 未返回有效结果，尝试其他搜索源")
            except Exception as e: 
                notices.append(f"⚠️ Tavily 搜索失败：{e}")

        if self._serpapi_key and GoogleSearch is not None:
            try:
                serp_payload = self._search_serpapi(
                    query=query,
                    fetch_full_page=fetch_full_page,
                    max_results=max_results,
                    max_tokens=max_tokens,
                )
                if serp_payload["results"]:
                    serp_payload["notices"] = notices + serp_payload.get("notices", [])
                    return serp_payload
                notices.append("⚠️ SerpApi 未返回有效结果，回退到通用搜索")
            except Exception as e:  
                notices.append(f"⚠️ SerpApi 搜索失败：{e}")

        try:
            ddg_payload = self._search_duckduckgo(
                query=query,
                fetch_full_page=fetch_full_page,
                max_results=max_results,
                max_tokens=max_tokens,
            )
            aggregated.extend(ddg_payload["results"])
            notices.extend(ddg_payload.get("notices", []))
            backend_used = ddg_payload.get("_backend", backend_used)
        except Exception as e:  
            notices.append(f"⚠️ DuckDuckGo 搜索失败：{e}")

        return _structured_payload(
            aggregated,
            _backend=backend_used,
            answer=answer,
            notices=notices,
        )
    
    def _format_text_response(self, *, query: str, payload: Dict[str, Any]) -> str:
        """格式化文本响应，便于人类阅读"""
        answer = payload.get("answer")
        notices = payload.get("notices") or []
        results = payload.get("results") or []
        _backend = payload.get("_backend", self._backend)

        lines = [f"🔍 搜索关键词：{query}", f"🧭 使用搜索源：{_backend}"]
        if answer:
            lines.append(f"💡 直接答案：{answer}")

        if results:
            lines.append("")
            lines.append("📚 参考来源：")
            for idx, item in enumerate(results, start=1):
                title = item.get("title") or item.get("url", "")
                lines.append(f"[{idx}] {title}")
                if item.get("content"):
                    lines.append(f"    {item['content']}")
                if item.get("url"):
                    lines.append(f"    来源: {item['url']}")
                lines.append("")
        else:
            lines.append("❌ 未找到相关搜索结果。")

        if notices:
            lines.append("⚠️ 注意事项：")
            for notice in notices:
                if notice:
                    lines.append(f"- {notice}")

        return "\n".join(line for line in lines if line is not None)
    


"""便捷函数"""
def search(query: str, _backend: str = "advanced") -> str:
    tool = SearchTool(_backend=_backend)
    return tool._run({"input": query, "_backend": _backend})  


def search_tavily(query: str) -> str:
    tool = SearchTool(_backend="tavily")
    return tool._run({"input": query, "_backend": "tavily"}) 


def search_serpapi(query: str) -> str:
    tool = SearchTool(_backend="serpapi")
    return tool._run({"input": query, "_backend": "serpapi"})  

def search_serpapi(query: str) -> str:
    tool = SearchTool(_backend="duckduckgo")
    return tool._run({"input": query, "_backend": "duckduckgo"})  


def search_advanced(query: str) -> str:
    tool = SearchTool(_backend="advanced")
    return tool._run({"input": query, "_backend": "advanced"})  
