"""子图executor定义
执行器节点，负责执行任务，并更新任务状态
输入: TodoItem
输出: TodoItem
"""
import asyncio
import json
from typing import Dict, Any, List, Optional
from datetime import datetime

from langchain_core.messages import SystemMessage
from langgraph.graph import StateGraph, START, END

from app.config import get_settings
from app.services.llm_service import get_llm
from app.tools.search import SearchTool
from app.tools.note_tool import NoteTool
from app.models.models import ExecutorState, TodoItem
from app.prompts import EXECUTOR_ANALYSIS_PROMPT, EXECUTOR_SUMMARY_PROMPT

llm = get_llm()
settings = get_settings()


def update_status_node(state: ExecutorState) -> ExecutorState:
    """更新任务状态为 in_progress"""
    todo_item = state["todo_item"].copy()
    todo_item["status"] = "in_progress"
    
    return {
        "todo_item": todo_item
    }


def search_node(state: ExecutorState) -> ExecutorState:
    """
    执行每个sub_task的搜索任务
    """
    todo_item = state["todo_item"]
    search_queries = todo_item.get("search_query", [])
    search_filters = todo_item.get("search_filters", {})
    
    if not search_queries:
        return {
            "search_results": "❌ 未提供搜索查询",
            "sources": [],
            "notices": ["警告：任务缺少搜索查询，无法执行搜索"]
        }
    
    queries_count = len(search_queries)

    # 执行搜索
    try:
        search_tool = SearchTool()
        all_results = []
        all_notices = [] # 针对每一条查询的notices
        
        # 对每个查询单独执行搜索
        for idx, query in enumerate(search_queries):
            if not query or not query.strip():
                all_notices.append(f"⚠️ 跳过空查询 #{idx + 1}")
                continue
            
            try:
                # 构建搜索参数
                search_params = {
                    "input": query.strip(),
                    "backend": "advanced",
                    "mode": "structured",  # 使用结构化模式以便合并结果
                    "fetch_full_page": True,
                    "max_results": 5,
                    "max_tokens_per_source": 2000,
                }
                
                # 执行搜索
                result = search_tool._run(parameters=search_params)
                
                all_results.append({
                    "query": query,
                    "results": result.get("results", []),
                    "backend": result.get("_backend", "unknown"),
                    "answer": result.get("answer"), # 针对每个查询的answer
                    "notices": result.get("notices", []) # 针对每个搜索结果的notices
                })
                    
            except Exception as e:
                error_msg = f"❌ 查询 '{query[:50]}...' 搜索失败: {str(e)}"
                all_notices.append(error_msg)
        
        # 合并所有搜索结果
        if not all_results:
            return {
                "search_results": "❌ 所有搜索查询都执行失败",
                "sources": [],
                "notices": all_notices
            }
        
        # 合并结构化结果
        merged_results = []
        merged_answers = []
        merged_notices = all_notices.copy() 
        
        for query_result in all_results:
            if "results" in query_result:
                merged_results.extend(query_result["results"])
                if query_result.get("answer"):
                    merged_answers.append(f"查询 '{query_result['query'][:50]}...': {query_result['answer']}")
                # merged_notices = 针对每条查询的notices + 针对每个搜索结果的notices
                merged_notices.extend(query_result.get("notices", []))
        
        # 基于URL去重
        seen_urls = set()
        unique_results = []
        for result in merged_results:
            url = result.get("url", "")
            if url and url not in seen_urls:
                seen_urls.add(url)
                unique_results.append(result)
            elif not url:
                # 如果没有URL，保留（可能是文本结果）
                unique_results.append(result)
        
        # 构建最终的结构化结果
        final_payload = {
            "results": unique_results,
            "_backend": "advanced" ,
            "answer": " | ".join(merged_answers) if merged_answers else None,
            "notices": merged_notices,
        }
        
        # 转换为文本格式以便后续分析
        search_tool = SearchTool()  # 重新实例化以使用格式化方法
        formatted_results = search_tool._format_text_response(
            query= " | ".join(search_queries),
            payload=final_payload
        )
        
        # 提取 sources（来源列表）
        sources = []
        for result in unique_results:
            title = result.get("title", "")
            url = result.get("url", "")
            if title or url:  # 至少要有 title 或 url
                sources.append({
                    "title": title or url or "无标题",
                    "url": url or ""
                })
        
        return {
            "search_results": formatted_results,
            "sources": sources,
            "notices": merged_notices
        }
        
    except Exception as e:
        error_msg = f"❌ 搜索执行失败: {str(e)}"
        return {
            "search_results": error_msg,
            "sources": [],
            "notices": [error_msg]
        }


def analyze_node(state: ExecutorState) -> ExecutorState:
    """分析搜索结果"""
    todo_item = state["todo_item"]
    search_results = state.get("search_results", "")
    
    if not search_results or search_results.startswith("❌"):
        return {
            "analysis": "无法进行分析：搜索结果为空或失败",
            "notices": state.get("notices", []) + ["警告：由于搜索失败，无法进行深度分析"]
        }
    
    objective = todo_item.get("objective", "")
    expected_coverage = todo_item.get("expected_coverage", "")
    
    # 构建分析提示词
    analysis_prompt = EXECUTOR_ANALYSIS_PROMPT.format(
        objective=objective,
        expected_coverage=expected_coverage if expected_coverage else "无特定要求",
        search_results=search_results
    )
    
    try:
        response = llm.invoke([SystemMessage(content=analysis_prompt)])
        analysis = response.content
        
        return {
            "analysis": analysis
        }
    except Exception as e:
        error_msg = f"❌ 分析失败: {str(e)}"
        return {
            "analysis": error_msg,
            "notices": state.get("notices", []) + [error_msg]
        }


def summarize_node(state: ExecutorState) -> ExecutorState:
    """生成任务摘要和来源摘要"""
    todo_item = state["todo_item"]
    analysis = state.get("analysis", "")
    search_results = state.get("search_results", "")
    
    if not analysis or analysis.startswith("❌"):
        return {
            "summary": "无法生成摘要：分析结果不可用",
            "sources_summary": "无法生成来源摘要：分析结果不可用"
        }
    
    objective = todo_item.get("objective", "")
    
    # 构建总结提示词
    summary_prompt = EXECUTOR_SUMMARY_PROMPT.format(
        objective=objective,
        analysis=analysis[:4000],  # 限制长度
        search_results=search_results
    )
    
    try:
        response = llm.invoke([SystemMessage(content=summary_prompt)])
        
        # 尝试解析JSON
        try:
            summary_data = json.loads(response.content)
            return {
                "summary": summary_data.get("summary", ""),
                "sources_summary": summary_data.get("sources_summary", "")
            }
        except json.JSONDecodeError:
            # 如果不是JSON，尝试提取摘要
            content = response.content
            # 简单提取：查找"summary"和"sources_summary"字段
            summary = content
            sources_summary = ""
            
            if '"summary"' in content or "'summary'" in content:
                # 尝试提取JSON值
                try:
                    # 使用正则或简单字符串处理
                    import re
                    summary_match = re.search(r'"summary"\s*:\s*"([^"]+)"', content)
                    sources_match = re.search(r'"sources_summary"\s*:\s*"([^"]+)"', content)
                    
                    if summary_match:
                        summary = summary_match.group(1)
                    if sources_match:
                        sources_summary = sources_match.group(1)
                except:
                    pass
            
            return {
                "summary": summary,
                "sources_summary": sources_summary if sources_summary else "来源信息提取失败"
            }
            
    except Exception as e:
        error_msg = f"❌ 摘要生成失败: {str(e)}"
        return {
            "summary": error_msg,
            "sources_summary": error_msg,
            "notices": state.get("notices", []) + [error_msg]
        }


def create_note_node(state: ExecutorState) -> ExecutorState:
    """创建研究笔记"""
    todo_item = state["todo_item"]
    summary = state.get("summary", "")
    analysis = state.get("analysis", "")
    sources = state.get("sources", [])
    
    # 如果摘要为空或失败，跳过创建笔记
    if not summary or summary.startswith("❌"):
        return {
            "notices": state.get("notices", []) + ["跳过创建笔记：摘要不可用"]
        }
    
    try:
        note_tool = NoteTool(workspace="./research_notes")
        
        # 格式化 sources 为 Markdown 列表
        sources_text = ""
        if sources:
            sources_lines = []
            for idx, source in enumerate(sources, 1):
                title = source.get("title", "无标题")
                url = source.get("url", "")
                if url:
                    sources_lines.append(f"{idx}. [{title}]({url})")
                else:
                    sources_lines.append(f"{idx}. {title}")
            sources_text = "\n".join(sources_lines)
        else:
            sources_text = "无来源信息"
        
        # 构建笔记内容
        note_content = f"""# {todo_item.get('objective', '研究任务')}

## 任务摘要
{summary}

## 详细分析
{analysis[:2000] if analysis else "无"}

## Sources
{sources_text}

## 任务信息
- 任务ID: {todo_item.get('task_id', 'N/A')}
- 子任务引用: {todo_item.get('sub_task_ref', 'N/A')}
- 优先级: {todo_item.get('priority', 'N/A')}
- 执行时间: {datetime.now().isoformat()}
"""
        
        # 创建笔记
        note_result = note_tool._run({
            "action": "create",
            "title": f"研究任务 {todo_item.get('task_id', 'N/A')}: {todo_item.get('objective', '')[:50]}",
            "content": note_content,
            "note_type": "task_state",
            "tags": ["research", f"task_{todo_item.get('task_id', 'N/A')}"]
        })
        
        # 提取笔记ID（从返回结果中）
        note_id = None
        if "ID: " in note_result:
            try:
                note_id = note_result.split("ID: ")[1].split("\n")[0].strip()
            except:
                pass
        
        return {
            "notices": state.get("notices", []) + [f"✅ 笔记创建成功: {note_id}" if note_id else "⚠️ 笔记创建完成但无法提取ID"]
        }
        
    except Exception as e:
        error_msg = f"⚠️ 创建笔记失败: {str(e)}"
        return {
            "notices": state.get("notices", []) + [error_msg]
        }


def finalize_node(state: ExecutorState) -> ExecutorState:
    """更新TodoItem状态"""
    todo_item = state["todo_item"].copy()
    
    # 更新所有字段
    todo_item["status"] = "completed"
    todo_item["summary"] = state.get("summary", "")
    todo_item["sources_summary"] = state.get("sources_summary", "")
    todo_item["sources"] = state.get("sources", [])
    
    # 合并notices
    existing_notices = todo_item.get("notices", [])
    new_notices = state.get("notices", [])
    todo_item["notices"] = existing_notices + new_notices
    
    # 尝试提取note_id（如果创建了笔记）
    notices = todo_item.get("notices", [])
    for notice in notices:
        if "笔记创建成功:" in notice:
            try:
                note_id = notice.split("笔记创建成功:")[1].strip()
                todo_item["note_id"] = note_id
                # 构建笔记路径
                todo_item["note_path"] = f"./research_notes/{note_id}.md"
                break
            except:
                pass
    
    return {
        "todo_item": todo_item
    }

def create_executor():
    """创建executor子图工作流"""
    workflow = StateGraph(ExecutorState)
    
    # 添加节点
    workflow.add_node("update_status", update_status_node)
    workflow.add_node("search", search_node)
    workflow.add_node("analyze", analyze_node)
    workflow.add_node("summarize", summarize_node)
    workflow.add_node("create_note", create_note_node)
    workflow.add_node("finalize", finalize_node)
    
    # 添加边
    workflow.add_edge(START, "update_status")
    workflow.add_edge("update_status", "search")
    workflow.add_edge("search", "analyze")
    workflow.add_edge("analyze", "summarize")
    workflow.add_edge("summarize", "create_note")
    workflow.add_edge("create_note", "finalize")
    workflow.add_edge("finalize", END)
    
    executor = workflow.compile()
    return executor


async def test():
    """节点功能测试"""
    executor = create_executor()
    
    # 创建测试任务
    test_todo: TodoItem = {
        "task_id": 1,
        "sub_task_ref": "分析玩家口碑",
        "objective": "分析《Battlefield 6》在2025年发布后，游戏社区玩家对其整体口碑的普遍看法",
        "search_query": ["Battlefield 6 player reviews 2025", "Battlefield 6 community feedback"],
        "search_filters": {
            "geography": "全球",
            "time_range": ["2025", "2026"],
        },
        "priority": 1,
        "expected_coverage": ["玩家评价", "社区反馈", "游戏体验"],
        "status": "pending",
        "summary": None,
        "sources_summary": None,
        "sources": [],
        "notices": [],
        "note_id": None,
        "note_path": None,
        "stream_token": None
    }
    
    initial_state: ExecutorState = {
        "todo_item": test_todo,
        "search_results": None,
        "sources": [],
        "analysis": None,
        "summary": None,
        "sources_summary": None,
        "notices": []
    }
    
    print("🚀 开始执行任务...")
    result = await executor.ainvoke(initial_state)
    
    print("\n" + "="*50)
    print("执行结果:")
    print("="*50)
    print(f"任务状态: {result['todo_item']['status']}")
    print(f"\n任务摘要:\n{result['todo_item'].get('summary', 'N/A')}")
    print(f"\n来源摘要:\n{result['todo_item'].get('sources_summary', 'N/A')}")
    print(f"\n注意事项: {result.get('notices', [])}")
    if result['todo_item'].get('note_id'):
        print(f"\n笔记ID: {result['todo_item']['note_id']}")
        print(f"笔记路径: {result['todo_item']['note_path']}")


if __name__ == "__main__":
    asyncio.run(test())