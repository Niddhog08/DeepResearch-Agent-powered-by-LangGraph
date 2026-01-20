"""报告生成节点，根据之前的所有todoItem生成一份完整的研究报告"""
import asyncio
import json
from typing import List, Dict, Any, Optional
from datetime import datetime

from langchain_core.messages import SystemMessage
from langgraph.graph import StateGraph, START, END

from app.config import get_settings
from app.services.llm_service import get_llm
from app.tools.note_tool import NoteTool
from app.models.models import ReporterState, TodoItem
from app.prompts import REPORTER_PROMPT

llm = get_llm()
settings = get_settings()


def prepare_data_node(state: ReporterState) -> ReporterState:
    """
    准备报告数据，整理所有completed状态的TodoItem的信息
    """
    todo_items = state.get("todo_items", [])
    
    if not todo_items:
        return {
            "report_markdown": "❌ 没有可用的研究任务数据",
            "notices": ["警告：TodoItem列表为空，无法生成报告"]
        }
    
    # 过滤出已完成的任务
    completed_items = [item for item in todo_items if item.get("status") == "completed"]
    
    if not completed_items:
        return {
            "report_markdown": "❌ 没有已完成的研究任务",
            "notices": ["警告：所有任务都未完成，无法生成报告"]
        }
    
    # 按priority和task_id进行升序排序
    completed_items.sort(key=lambda x: (x.get("priority", 999), x.get("task_id", 999)))
    
    return {
        "todo_items": completed_items,
        "notices": state.get("notices", []) + [f"✅ 已准备 {len(completed_items)} 个已完成任务的数据"]
    }


def generate_report_node(state: ReporterState) -> ReporterState:
    """
    构建任务摘要，使用LLM生成研究报告
    """
    todo_items = state.get("todo_items", [])
    user_query = state.get("user_query", "")
    
    if not todo_items:
        return {
            "report_markdown": "❌ 无法生成报告：没有可用的任务数据",
            "notices": state.get("notices", []) + ["错误：任务数据为空"]
        }
    
    # 构建任务摘要，用于prompt
    tasks_summary_parts = []
    for item in todo_items:
        sources_text = ""
        sources = item.get("sources", [])
        if sources:
            sources_list = []
            for source in sources[:10]:  # 限制每个任务最多显示10个来源
                title = source.get("title", "无标题")
                url = source.get("url", "")
                if url:
                    sources_list.append(f"  - [{title}]({url})")
                else:
                    sources_list.append(f"  - {title}")
            sources_text = "\n".join(sources_list)
        else:
            sources_text = "  - 无来源信息"
        
        task_detail = f"""
### 任务 {item.get('task_id', 'N/A')}: {item.get('objective', 'N/A')}

**子任务引用**: {item.get('sub_task_ref', 'N/A')}
**优先级**: {item.get('priority', 'N/A')}

**任务摘要**:
{item.get('summary', '无摘要')}

**来源摘要**:
{item.get('sources_summary', '无来源摘要')}

**信息来源**:
{sources_text}

**注意事项**:
{chr(10).join(f"- {notice}" for notice in item.get('notices', [])) if item.get('notices') else "- 无"}
"""
        tasks_summary_parts.append(task_detail)
    
    tasks_summary = "\n".join(tasks_summary_parts)
    
    # 构建报告生成提示词
    report_prompt = REPORTER_PROMPT.format(
        user_query=user_query or "研究任务",
        tasks_summary=tasks_summary
    )
    
    try:
        response = llm.invoke([SystemMessage(content=report_prompt)])
        report_markdown = response.content.strip()
        
        # 确保报告以Markdown格式开始
        if not report_markdown.startswith("#"):
            # 如果没有标题，添加一个
            report_markdown = f"# 研究报告\n\n{report_markdown}"
        
        return {
            "report_markdown": report_markdown,
            "notices": state.get("notices", []) + ["✅ 报告生成成功"]
        }
        
    except Exception as e:
        error_msg = f"❌ 报告生成失败: {str(e)}"
        return {
            "report_markdown": error_msg,
            "notices": state.get("notices", []) + [error_msg]
        }


def format_report_node(state: ReporterState) -> ReporterState:
    """格式化报告，添加元数据和来源汇总"""
    report_markdown = state.get("report_markdown", "")
    todo_items = state.get("todo_items", [])
    user_query = state.get("user_query", "")
    
    if not report_markdown or report_markdown.startswith("❌"):
        return {
            "notices": state.get("notices", []) + ["⚠️ 跳过格式化：报告生成失败"]
        }
    
    # 收集所有来源（去重）
    all_sources = []
    seen_urls = set()
    
    for item in todo_items:
        sources = item.get("sources", [])
        for source in sources:
            url = source.get("url", "")
            if url and url not in seen_urls:
                seen_urls.add(url)
                all_sources.append(source)
            elif not url:
                # 没有URL的来源也保留（可能是文本来源）
                title = source.get("title", "")
                if title and title not in [s.get("title", "") for s in all_sources]:
                    all_sources.append(source)
    
    # 构建完整的报告（添加元数据和来源）
    formatted_report = f"""{report_markdown}

---

## 报告元数据

**生成时间**: {datetime.now().strftime("%Y年%m月%d日 %H:%M:%S")}
**研究任务数**: {len(todo_items)}
**信息来源总数**: {len(all_sources)}
**原始查询**: {user_query or "未提供"}

## 完整参考文献

"""
    
    # 添加所有来源
    if all_sources:
        for idx, source in enumerate(all_sources, 1):
            title = source.get("title", "无标题")
            url = source.get("url", "")
            if url:
                formatted_report += f"{idx}. [{title}]({url})\n"
            else:
                formatted_report += f"{idx}. {title}\n"
    else:
        formatted_report += "无可用来源信息\n"
    
    # 添加任务详情（可选）
    formatted_report += "\n---\n\n## 研究任务详情\n\n"
    for item in todo_items:
        formatted_report += f"""
### 任务 {item.get('task_id', 'N/A')}
- **目标**: {item.get('objective', 'N/A')}
- **状态**: {item.get('status', 'N/A')}
- **笔记ID**: {item.get('note_id', 'N/A') if item.get('note_id') else '未创建笔记'}
"""
    
    return {
        "report_markdown": formatted_report,
        "notices": state.get("notices", []) + ["✅ 报告格式化完成"]
    }


def save_report_node(state: ReporterState) -> ReporterState:
    """将报告保存为笔记"""
    report_markdown = state.get("report_markdown", "")
    
    if not report_markdown or report_markdown.startswith("❌"):
        return {
            "notices": state.get("notices", []) + ["⚠️ 跳过保存报告：报告不可用"]
        }
    
    try:
        note_tool = NoteTool(workspace="./research_notes")
        user_query = state.get("user_query", "研究报告")
        
        # 提取报告标题（第一行）
        title = "研究报告"
        lines = report_markdown.split("\n")
        for line in lines:
            if line.startswith("# "):
                title = line[2:].strip()
                break
        
        # 创建笔记
        note_result = note_tool._run({
            "action": "create",
            "title": f"研究报告: {title[:50]}",
            "content": report_markdown,
            "note_type": "reference",
            "tags": ["report", "research", datetime.now().strftime("%Y%m%d")]
        })
        
        # 提取笔记ID
        note_id = None
        if "ID: " in note_result:
            try:
                note_id = note_result.split("ID: ")[1].split("\n")[0].strip()
            except:
                pass
        
        if note_id:
            return {
                "report_note_id": note_id,
                "report_note_path": f"./research_notes/{note_id}.md",
                "notices": state.get("notices", []) + [f"✅ 报告已保存为笔记: {note_id}"]
            }
        else:
            return {
                "notices": state.get("notices", []) + ["⚠️ 报告保存完成但无法提取笔记ID"]
            }
            
    except Exception as e:
        error_msg = f"⚠️ 保存报告失败: {str(e)}"
        return {
            "notices": state.get("notices", []) + [error_msg]
        }


def create_reporter():
    """创建reporter子图工作流"""
    workflow = StateGraph(ReporterState)
    
    # 添加节点
    workflow.add_node("prepare_data", prepare_data_node)
    workflow.add_node("generate_report", generate_report_node)
    workflow.add_node("format_report", format_report_node)
    workflow.add_node("save_report", save_report_node)
    
    # 添加边
    workflow.add_edge(START, "prepare_data")
    workflow.add_edge("prepare_data", "generate_report")
    workflow.add_edge("generate_report", "format_report")
    workflow.add_edge("format_report", "save_report")
    workflow.add_edge("save_report", END)
    
    reporter = workflow.compile()
    return reporter


async def test():
    """节点功能测试"""
    reporter = create_reporter()
    
    # 创建测试数据
    test_todo_items: List[TodoItem] = [
        {
            "task_id": 0,
            "sub_task_ref": "分析玩家口碑",
            "objective": "分析《Battlefield 6》在2025年发布后，游戏社区玩家对其整体口碑的普遍看法",
            "search_query": ["Battlefield 6 player reviews 2025"],
            "search_filters": {},
            "priority": 1,
            "expected_coverage": ["玩家评价", "社区反馈"],
            "status": "completed",
            "summary": "研究发现《Battlefield 6》在2025年发布后，玩家社区对其整体评价呈现褒贬不一的态势。正面评价主要集中在游戏的画面表现和音效设计上，而负面评价则主要针对服务器稳定性和游戏平衡性问题。",
            "sources_summary": "本次研究共收集了5个来源，包括Reddit社区讨论、YouTube游戏评测、专业游戏媒体IGN和GameSpot的评测文章。主要来源包括玩家社区意见和专业媒体评测，整体可信度较高。",
            "sources": [
                {"title": "Battlefield 6 Player Reviews on Reddit", "url": "https://reddit.com/r/battlefield6"},
                {"title": "IGN Battlefield 6 Review", "url": "https://ign.com/battlefield6-review"},
                {"title": "GameSpot Battlefield 6 Analysis", "url": "https://gamespot.com/battlefield6"}
            ],
            "notices": [],
            "note_id": None,
            "note_path": None,
            "stream_token": None
        },
        {
            "task_id": 1,
            "sub_task_ref": "梳理讨论焦点",
            "objective": "梳理玩家口碑中的具体讨论焦点，包括游戏玩法、技术优化、音效与画质等",
            "search_query": ["Battlefield 6 gameplay discussion", "Battlefield 6 performance issues"],
            "search_filters": {},
            "priority": 2,
            "expected_coverage": ["游戏玩法", "技术优化"],
            "status": "completed",
            "summary": "玩家讨论焦点主要集中在三个方面：1) 游戏玩法方面，玩家对新的战斗机制评价积极；2) 技术优化方面，PC性能表现存在争议，部分玩家报告帧率不稳定；3) 音效与画质获得普遍好评。",
            "sources_summary": "收集了4个来源，包括技术评测网站和玩家论坛讨论。",
            "sources": [
                {"title": "PC Performance Analysis", "url": "https://techreview.com/battlefield6-performance"},
                {"title": "Gameplay Discussion Forum", "url": "https://forum.com/battlefield6-gameplay"}
            ],
            "notices": [],
            "note_id": None,
            "note_path": None,
            "stream_token": None
        }
    ]
    
    initial_state: ReporterState = {
        "todo_items": test_todo_items,
        "user_query": "分析《Battlefield 6》在2025年发布后的玩家口碑",
        "report_markdown": None,
        "report_note_id": None,
        "report_note_path": None,
        "notices": []
    }
    
    print("🚀 开始生成研究报告...")
    result = await reporter.ainvoke(initial_state)
    
    print("\n" + "="*50)
    print("报告生成结果:")
    print("="*50)
    print(f"报告长度: {len(result.get('report_markdown', ''))} 字符")
    print(f"\n报告预览（前500字符）:\n{result.get('report_markdown', '')[:500]}...")
    print(f"\n注意事项: {result.get('notices', [])}")
    if result.get('report_note_id'):
        print(f"\n笔记ID: {result['report_note_id']}")
        print(f"笔记路径: {result['report_note_path']}")


if __name__ == "__main__":
    asyncio.run(test())
