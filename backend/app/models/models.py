
import operator
from dataclasses import dataclass, field
from typing import List, Optional, TypedDict, Any, Dict, Literal
from langgraph.graph.message import add_messages

from typing_extensions import Annotated

"""数据模型定义"""
class TodoItem(TypedDict):
    """单个待办任务项。包含executor和evaluator两个子模块所需的功能字段"""
    # planner
    task_id: int
    sub_task_ref: str
    objective: str

    search_query: List[str] = field(default=None)
    search_filters: Dict[str,Any] = field(default=None)
    priority: int
    expected_coverage: List[str] = field(default=None)

    status: Literal["pending", "in_progress", "completed"] = field(default="pending")
    summary: Optional[str] = field(default=None)
    sources_summary: Optional[str] = field(default=None) 
    sources: List[Dict[str, str]] = field(default_factory=list)  # 来源列表，格式: [{"title": str, "url": str}]
    notices: List[str] = field(default_factory=list)

    note_id: Optional[str] = field(default=None)
    note_path: Optional[str] = field(default=None)


"""状态模型定义"""
class QueryParserState(TypedDict):
    """问题解析状态模型"""
    messages: Annotated[list, add_messages]
    user_query: str # 经过简单理解后的用户问题
    search_query: str # 搜索关键词
    search_results: str
    step: str
    need_clarification: bool # 是否需要澄清
    questions: List[str] # 澄清问题
    clarification_answer: List[str] # 澄清答案
    structured_query: Dict[str,Any]

class PlannerState(TypedDict):
    """问题规划状态模型"""
    sub_task: List[str] = field(default=[])
    domain: List[str] = field(default=[])
    constraints: Dict[str,Any]
    research_plan: List[TodoItem]

class ExecutorState(TypedDict, total=False):
    """执行器状态模型"""
    todo_item: TodoItem  # 待执行的任务项
    search_results: Optional[str]  # 搜索结果
    sources: List[Dict[str, str]]  # 来源列表，格式: [{"title": str, "url": str}]
    analysis: Optional[str]  # 分析结果
    summary: Optional[str]  # 任务摘要
    sources_summary: Optional[str]  # 来源摘要
    notices: List[str]  # 注意事项

class ReporterState(TypedDict, total=False):
    """报告生成器状态模型"""
    todo_items: List[TodoItem]  # 已完成的任务项列表
    user_query: Optional[str]  # 原始用户查询
    report_markdown: Optional[str]  # 生成的Markdown报告
    report_note_id: Optional[str]  # 报告笔记ID（如果保存了笔记）
    report_note_path: Optional[str]  # 报告笔记路径
    notices: List[str]  # 注意事项

