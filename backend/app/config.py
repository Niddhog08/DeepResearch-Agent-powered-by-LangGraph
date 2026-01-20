"""配置管理模块"""

import os
from pathlib import Path
from typing import List, Literal
from pydantic_settings import BaseSettings
from dotenv import load_dotenv

# 加载环境变量
# 首先尝试加载当前目录的.env
load_dotenv()

# 然后尝试加载app目录下的.env
app_env = Path(__file__).parent / ".env"
if app_env.exists():
    load_dotenv(app_env, override=False)  # 不覆盖已有的环境变量


class Settings(BaseSettings):
    """应用配置"""
    # 搜索配置
    search_api : Literal["tavily","serpapi","duckduckgo","advanced"] = "advanced"
    MAX_WEB_RESEARCH_LOOPS: int = 3 # 研究迭代深度
    FETCH_FULL_PAGE: bool = True # 是否抓取完整的网页内容

    # NoteTool配置
    enable_note: bool = True # 是否启用笔记功能
    notes_workspace: str = "./notes" # 持久化笔记的的存储路径

    # 应用基本配置
    app_name: str = "DeepResearch深度研究助手"
    app_version: str = "1.0.0"
    debug: bool = False

    # 服务器配置
    host: str = "0.0.0.0"
    port: int = 8000

    # CORS配置 - 使用字符串,在代码中分割
    # 为了允许前端向后端服务发送跨域请求，就必须在后端以 CORS 的方式允许那个前端地址。否则浏览器会阻止请求。
    cors_origins: str = "http://localhost:5173,http://localhost:3000,http://127.0.0.1:5173,http://127.0.0.1:3000"

    # LLM配置 
    llm_api_key: str = ""
    llm_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    llm_model_name: str = "deepseek/deepseek-r1:free"
    llm_timeout: int = 60
    llm_temperature: float = 0
    
    # 日志配置
    log_level: str = "INFO"

    # 搜索工具api_key
    tavily_api_key: str = ""
    serpapi_api_key: str = ""

    # 自动加载环境中的env文件(优先级：参数-环境变量-默认值)
    class Config:
        env_file = ".env"
        case_sensitive = False # 环境变量不区分大小写
        extra = "ignore"  # 忽略额外的环境变量

    def get_cors_origins_list(self) -> List[str]:
        """获取CORS origins列表"""
        return [origin.strip() for origin in self.cors_origins.split(',')]


# 创建全局配置实例
settings = Settings()

def get_settings() -> Settings:
    """获取配置实例"""
    return settings

# 验证关键的配置
def validate_config():
    """验证配置是否完整"""
    errors = []
    warnings = []

    # HelloAgentsLLM会自动从LLM_API_KEY读取,不强制要求OPENAI_API_KEY
    llm_api_key = os.getenv("LLM_API_KEY") or os.getenv("ALIYUN_API_KEY")
    if not llm_api_key:
        warnings.append("LLM_API_KEY或ALIYUN_API_KEY未配置,LLM功能可能无法使用")

    if errors:
        error_msg = "配置错误:\n" + "\n".join(f"  - {e}" for e in errors)
        raise ValueError(error_msg)

    if warnings:
        print("\n⚠️  配置警告:")
        for w in warnings:
            print(f"  - {w}")

    return True
