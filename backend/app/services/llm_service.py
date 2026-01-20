"""LLM服务模块"""
from langchain_openai import ChatOpenAI

from ..config import get_settings

# 全局LLM实例
_llm_instance = None

# 如果针对不同的场景需要使用不用的LLM实例，可以继续扩展
def get_llm() -> ChatOpenAI:
    """
    获取LLM实例(单例模式)
    
    Returns:
        ChatOpenAI实例
    """
    global _llm_instance
    if _llm_instance is None:
        settings = get_settings()
        _llm_instance = ChatOpenAI(
            model = settings.llm_model_name,
            api_key=settings.llm_api_key,
            base_url=settings.llm_base_url,
            temperature=settings.llm_temperature,
            timeout=settings.llm_timeout
        )
        print(f"✅ LLM服务初始化成功! 模型: {settings.llm_model_name}")

    return _llm_instance

def reset_llm():
    """重置LLM实例(用于测试或重新配置)"""
    global _llm_instance
    _llm_instance = None
