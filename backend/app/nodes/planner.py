"""子图planner定义"""
import asyncio
import json
from typing import List, Dict, Any

from langchain.agents import create_agent
from langgraph.graph import StateGraph, START, END
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage

from app.config import get_settings
from app.services.llm_service import get_llm
from app.models.models import PlannerState
from app.models.models import TodoItem
from app.prompts import PLANNER_PROMPT

llm = get_llm()
settings = get_settings()

def planner_node(state: PlannerState) -> PlannerState:
    sub_task = state['sub_task']
    domain = state['domain']
    constraints = state['constraints']
    planner_prompt = PLANNER_PROMPT.format(sub_task=sub_task,domain=domain,constraints=constraints)
    response = llm.invoke([SystemMessage(content=planner_prompt)])

    try:
        print("=======Planer原始Json输出==========", response.content)
        planner_output = json.loads(response.content)
        research_plan = build_research_plan(
            planner_output = planner_output
        )
        return{
            "research_plan":research_plan
        }

    except json.JSONDecodeError as e:
        print(f"❌ JSON解析失败: {e}")
        return{
                "research_plan":[]
        }

def build_research_plan(
    planner_output: Dict[str, Any]
) -> List[TodoItem]:
    """
    将 LLM Planner 输出转换为 ResearchPlan 列表
    """
    plans: List[TodoItem] = []

    raw_plans = planner_output.get("research_plan", [])

    for idx, item in enumerate(raw_plans):
        plan: TodoItem = {
            "task_id": idx,
            "sub_task_ref": item.get("sub_task_ref", ""),
            "objective": item.get("objective", ""),
            "search_query": item.get("search_queries", []),  # LLM输出使用search_queries，但TodoItem使用search_query
            "search_filters": {
                "geography": item.get("search_filters", {}).get("geography", []),
                "time_range": item.get("search_filters", {}).get("time_range", []),
            },
            "priority": int(item.get("priority", 3)),
            "expected_coverage": item.get("expected_coverage", ""),
            "status": "pending",  # 初始化状态
            "summary": None,
            "sources_summary": None,
            "sources": [],
            "notices": [],
            "note_id": None,
            "note_path": None,
        }
        plans.append(plan)

    return plans

def create_planner():
    workflow = StateGraph(PlannerState)
    workflow.add_node("planner",planner_node)
    workflow.add_edge(START,"planner")
    workflow.add_edge("planner",END)
    planner = workflow.compile()
    return planner

async def test():
    """节点功能测试"""
    planner = create_planner()
    initial_state = {
            "sub_task": [
'分析《Battlefield 6》在2025年发布后，游戏社区（如Reddit、YouTube、专业游戏论坛）玩家对其整体口碑的普遍看法和主要情绪（正面、负面或褒贬不一）',
 '梳理玩家口碑中的具体讨论焦 点，包括但不限于游戏玩法、技术优化（PC性能表现、画面帧率稳定性）、音效与画质、服务器状况及游戏平衡性等',
 '评估当前（2025年10月至2025年11月期间）的玩家口碑数据来源与代表性，区分不同区域或玩家群体（如中国大陆玩家与海外玩家）之间的评价差异',
 '对比《Battlefield 6》的玩家口碑与同期媒体评价（如IGN、GameSpot等发布的评测与评分）之间的吻合度与分歧点', 
'总结《Battlefield 6》的口碑现状（褒贬不一、趋于积极或消极等），并为潜在购买者提供基于当前口碑的综合购买参考建议'],
            "domain": ['文化研究', '科技'],
            "constraints":{
                "geography": '全球',
                "time_range": ['2025', '2026'], 
                "depth": 'medium',
                "source_limit": ['需要包含玩家社区意见来源（如Reddit、YouTube评论、游戏论坛） 、专业游戏媒体评测'],
            }
    }
    result = await planner.ainvoke(initial_state)
    print(result)

if __name__ == "__main__":
    asyncio.run(test())

