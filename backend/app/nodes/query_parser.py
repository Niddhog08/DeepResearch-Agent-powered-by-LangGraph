"""子图queryparser定义"""
import json
import asyncio

from langchain.agents import create_agent
from typing import TypedDict, Annotated
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from typing import Dict, Any

from app.config import get_settings
from app.services.llm_service import get_llm
from app.tools.search import SearchTool
from app.prompts import QUERY_PARSER_PROMPT
from app.prompts import CLARIFY_PROMPT
from app.models.models import QueryParserState

llm = get_llm()
settings = get_settings()

def clarify_node(state: QueryParserState) -> QueryParserState:
    """澄清用户查询以生成更具体的问题"""

    # 获取最新的用户消息
    user_message = ""
    for msg in reversed(state["messages"]):
        if isinstance(msg, HumanMessage):
            user_message = msg.content
            break
    clarify_prompt = CLARIFY_PROMPT.format(raw_query=user_message)
    response = llm.invoke([SystemMessage(content=clarify_prompt)])
    
    # 解析json
    try:
        response_data = json.loads(response.content)
        need_clarification = response_data.get("need_clarification",False)
        questions = response_data.get("questions",[])
        return{
                "need_clarification": need_clarification,
                "questions": questions
        }
    except json.JSONDecodeError as e:
        print(f"❌ QueryParser JSON解析失败: {e}")
        return{
                "need_clarification": False,
                "questions": []
        }
    
    
def get_clarification_node(state: QueryParserState) -> QueryParserState:
    """获取用户澄清回答，终端测试简化版"""
    # 若不需要对问题进行澄清则返回空列表
    if state["need_clarification"] == False:
        return {
                "questions": [],
                "clarification_answer": []
        }
    
    questions = state["questions"]
    if not questions:
        return {
                "clarification_answer": []
        }
    
    print("\n=== 需要澄清以下问题以继续 ===")
    clarification_answer = []
    for i, q in enumerate(questions):
        # 同步阻塞，等待用户在终端输入
        answer = input(f"Q{i+1}: {q}\n您的回答: ")
        clarification_answer.append(answer)
    
    return{
            "clarification_answer": clarification_answer
    }

def understand_query_node(state: QueryParserState) -> QueryParserState:
    
    """理解用户查询并生成搜索关键字"""
    # 获取最新的用户消息
    user_message = ""
    for msg in reversed(state["messages"]):
        if isinstance(msg, HumanMessage):
            user_message = msg.content
            break

    questions = state["questions"]
    clarification_answer = state["clarification_answer"]
    understand_prompt = f"""分析以下内容：
用户原始问题：{user_message}
需要澄清的问题：{questions}
澄清问题的用户回答： {clarification_answer}

请完成两个任务：
1. 简洁总结用户想要了解什么
2. 生成最适合搜索的关键词（中英文均可，要精准）

回答格式：
理解：[用户需求总结]
搜索词：[最佳搜索关键词]"""
    
    response = llm.invoke([SystemMessage(content=understand_prompt)])

    # 提取关键词
    response_text = response.content
    search_query = user_message # 默认使用用户的原始问题
    if "搜索词：" in response_text:
        search_query = response_text.split("搜索词：")[1].strip()
    elif "搜索关键词：" in response_text:
        search_query = response_text.split("搜索关键词：")[1].strip()

    return{
            "user_query": response_text, # 经过LLM初步解析的用户问题，而非用户的原始问题
            "search_query": search_query,
            "step": "understood",
            "messages": [AIMessage(content=f"我理解您的需求：{response_text}")]
    }

def search_node(state: QueryParserState) -> QueryParserState:
    search_tool = SearchTool()
    params = {
        "query": state["search_query"],
        "backend": "advanced",
        "mode": "text",
        "fetch_full_page": True,
        "max_results": 5,
        "max_tokens_per_source": 2000,
    }
    search_results = search_tool._run(parameters=params)
    return {
            "search_results": search_results,
            "step": "searched",
            "messages": [AIMessage(content=f"✅ 搜索(完成！找到了相关信息。")]
    }

def structured_query_node(state: QueryParserState) -> QueryParserState:
    """生成结构化问题"""
    query = state["user_query"]
    knowledge = state["search_results"]
    clarify_query = state["questions"]
    clarification = state["clarification_answer"]
    structured_prompt = QUERY_PARSER_PROMPT.format(
        query=query,
        knowledge=knowledge,
        clarify_query=clarify_query,
        clarification=clarification
    )
    response  = llm.invoke([SystemMessage(content=structured_prompt)])
    response_data = json.loads(response.content)
    
    return{
            "structured_query": response_data
    }
    
def create_query_parser():
    workflow = StateGraph(QueryParserState)
    workflow.add_node("clarify",clarify_node)
    workflow.add_node("clarification",get_clarification_node)
    workflow.add_node("understand",understand_query_node)
    workflow.add_node("search",search_node)
    workflow.add_node("structured_query",structured_query_node)
    
    workflow.add_edge(START,"clarify")
    workflow.add_edge("clarify","clarification")
    workflow.add_edge("clarification","understand")
    workflow.add_edge("understand","search")
    workflow.add_edge("search","structured_query")
    workflow.add_edge("structured_query",END)

    query_parser = workflow.compile()
    return query_parser

async def test():
    """节点功能测试"""
    query_parser = create_query_parser()
    user_input = input("🤔 您想了解什么: ").strip()
    initial_state = {
            "messages": [HumanMessage(content=user_input)],
            "user_query": "",
            "search_query": "", 
            "search_results": "",
            "step": "", 
            "need_clarification": False,
            "questions": [],
            "clarification_answer": [],
            "structured_query": {}
    }
    result = await query_parser.ainvoke(initial_state)
    print(result)

if __name__ == "__main__":
    asyncio.run(test())


