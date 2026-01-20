"""总体Agent定义，整合query_parser、planner、executor、reporter四个子图节点"""
import asyncio
from typing import List, Dict, Any, Optional, TypedDict
from langchain_core.messages import HumanMessage
from langgraph.graph import StateGraph, START, END

from app.models.models import (
    QueryParserState,
    PlannerState,
    ExecutorState,
    ReporterState,
    TodoItem
)
from app.nodes.query_parser import create_query_parser
from app.nodes.planner import create_planner
from app.nodes.executor import create_executor
from app.nodes.reporter import create_reporter


class AgentState(TypedDict):
    """总体Agent状态模型，整合所有子图的状态"""
    # 用户输入
    user_message: str
    messages: List[Any]
    
    # QueryParser输出
    user_query: str
    search_query: str
    search_results: str
    structured_query: Dict[str, Any]
    need_clarification: bool
    questions: List[str]
    clarification_answer: List[str]
    
    # Planner输出
    sub_task: List[str]
    domain: List[str]
    constraints: Dict[str, Any]
    research_plan: List[TodoItem]  # 研究计划（TodoItem列表）
    
    # Executor输出（所有任务的执行结果）
    completed_tasks: List[TodoItem]  # 已完成的任务列表
    
    # Reporter输出
    report_markdown: Optional[str]
    report_note_id: Optional[str]
    report_note_path: Optional[str]
    
    # 通用字段
    notices: List[str]
    step: str


async def query_parser_node(state: AgentState) -> AgentState:
    """调用query_parser子图解析用户查询"""
    query_parser = create_query_parser()
    
    # 构建QueryParserState
    query_parser_state: QueryParserState = {
        "messages": [HumanMessage(content=state["user_message"])],
        "user_query": "",
        "search_query": "",
        "search_results": "",
        "step": "",
        "need_clarification": False,
        "questions": [],
        "clarification_answer": [],
        "structured_query": {}
    }
    
    # 异步调用query_parser
    result = await query_parser.ainvoke(query_parser_state)
    
    # 提取结构化查询
    structured_query = result.get("structured_query", {})
    
    return {
        "user_query": result.get("user_query", ""),
        "search_query": result.get("search_query", ""),
        "search_results": result.get("search_results", ""),
        "structured_query": structured_query,
        "need_clarification": result.get("need_clarification", False),
        "questions": result.get("questions", []),
        "clarification_answer": result.get("clarification_answer", []),
        "step": "query_parsed",
        "notices": state.get("notices", []) + ["✅ 查询解析完成"]
    }


async def planner_node(state: AgentState) -> AgentState:
    """调用planner子图生成研究计划"""
    planner = create_planner()
    
    # 从structured_query中提取信息
    structured_query = state.get("structured_query", {})
    
    # 构建PlannerState
    planner_state: PlannerState = {
        "sub_task": structured_query.get("sub_task", []),
        "domain": structured_query.get("domain", []),
        "constraints": structured_query.get("constraints", {}),
        "research_plan": []
    }
    
    
    result = await planner.ainvoke(planner_state)
    
    research_plan = result.get("research_plan", [])
    
    return {
        "sub_task": planner_state["sub_task"],
        "domain": planner_state["domain"],
        "constraints": planner_state["constraints"],
        "research_plan": research_plan,
        "step": "planned",
        "notices": state.get("notices", []) + [f"✅ 研究计划生成完成，共 {len(research_plan)} 个任务"]
    }


async def execute_single_task(executor, todo_item: TodoItem) -> TodoItem:
    """执行单个任务"""
    executor_state: ExecutorState = {
        "todo_item": todo_item,
        "search_results": None,
        "sources": [],
        "analysis": None,
        "summary": None,
        "sources_summary": None,
        "notices": []
    }
    
    result = await executor.ainvoke(executor_state)
    return result["todo_item"]


async def execute_tasks_async(research_plan: List[TodoItem]) -> List[TodoItem]:
    """根据priority优先级异步执行所有任务"""
    if not research_plan:
        return []
    
    # 按priority排序（priority越小优先级越高）
    sorted_tasks = sorted(research_plan, key=lambda x: x.get("priority", 999))
    
    # 创建executor实例
    executor = create_executor()
    
    # 创建所有任务的异步执行任务
    tasks = [execute_single_task(executor, todo_item) for todo_item in sorted_tasks]
    
    # 并发执行所有任务
    completed_tasks = await asyncio.gather(*tasks)
    
    return list(completed_tasks)


async def executor_node(state: AgentState) -> AgentState:
    """调用executor子图异步执行所有研究任务"""
    research_plan = state.get("research_plan", [])
    
    if not research_plan:
        return {
            "completed_tasks": [],
            "step": "executed",
            "notices": state.get("notices", []) + ["⚠️ 没有待执行的任务"]
        }
    
    # 异步执行所有任务
    completed_tasks = await execute_tasks_async(research_plan)
    
    # 统计完成情况
    completed_count = len([t for t in completed_tasks if t.get("status") == "completed"])
    total_count = len(completed_tasks)
    
    return {
        "completed_tasks": completed_tasks,
        "step": "executed",
        "notices": state.get("notices", []) + [
            f"✅ 任务执行完成: {completed_count}/{total_count} 个任务成功完成"
        ]
    }


async def reporter_node(state: AgentState) -> AgentState:
    """调用reporter子图生成最终报告"""
    reporter = create_reporter()
    
    completed_tasks = state.get("completed_tasks", [])
    user_query = state.get("user_query", state.get("user_message", ""))
    
    # 构建ReporterState
    reporter_state: ReporterState = {
        "todo_items": completed_tasks,
        "user_query": user_query,
        "report_markdown": None,
        "report_note_id": None,
        "report_note_path": None,
        "notices": []
    }
    
    # 异步调用reporter
    result = await reporter.ainvoke(reporter_state)
    
    return {
        "report_markdown": result.get("report_markdown", ""),
        "report_note_id": result.get("report_note_id"),
        "report_note_path": result.get("report_note_path"),
        "step": "completed",
        "notices": state.get("notices", []) + result.get("notices", [])
    }


def create_agent():
    """创建总体Agent工作流"""
    workflow = StateGraph(AgentState)
    
    # 添加节点
    workflow.add_node("query_parser", query_parser_node)
    workflow.add_node("planner", planner_node)
    workflow.add_node("executor", executor_node)
    workflow.add_node("reporter", reporter_node)
    
    # 添加边
    workflow.add_edge(START, "query_parser")
    workflow.add_edge("query_parser", "planner")
    workflow.add_edge("planner", "executor")
    workflow.add_edge("executor", "reporter")
    workflow.add_edge("reporter", END)
    
    agent = workflow.compile()
    return agent


async def test():
    """Agent功能测试"""
    agent = create_agent()
    
    user_input = input("🤔 您想了解什么: ").strip()
    
    initial_state: AgentState = {
        "user_message": user_input,
        "messages": [],
        "user_query": "",
        "search_query": "",
        "search_results": "",
        "structured_query": {},
        "need_clarification": False,
        "questions": [],
        "clarification_answer": [],
        "sub_task": [],
        "domain": [],
        "constraints": {},
        "research_plan": [],
        "completed_tasks": [],
        "report_markdown": None,
        "report_note_id": None,
        "report_note_path": None,
        "notices": [],
        "step": ""
    }
    
    print("\n🚀 开始执行研究任务...")
    print("=" * 60)
    
    result = await agent.ainvoke(initial_state)
    
    print("\n" + "=" * 60)
    print("研究任务执行完成！")
    print("=" * 60)
    print(f"\n执行步骤: {result.get('step', 'N/A')}")
    print(f"\n研究计划任务数: {len(result.get('research_plan', []))}")
    print(f"完成任务数: {len(result.get('completed_tasks', []))}")
    
    if result.get("report_markdown"):
        print(f"\n报告长度: {len(result['report_markdown'])} 字符")
        print(f"\n报告预览（前500字符）:\n{result['report_markdown'][:500]}...")
    
    if result.get("report_note_id"):
        print(f"\n报告笔记ID: {result['report_note_id']}")
        print(f"报告笔记路径: {result['report_note_path']}")
    
    print(f"\n注意事项: {result.get('notices', [])}")


if __name__ == "__main__":
    import asyncio
    asyncio.run(test())
