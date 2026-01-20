"""DeepResearch 深度研究助手 - 主入口文件"""
import asyncio
import sys
from pathlib import Path

from app.agents.agent import create_agent, AgentState
from app.config import get_settings, validate_config

settings = get_settings()


def print_banner():
    """打印欢迎横幅"""
    banner = f"""
{'=' * 70}
  {settings.app_name} v{settings.app_version}
{'=' * 70}
"""
    print(banner)


def create_initial_state(user_message: str) -> AgentState:
    """创建初始状态"""
    return {
        "user_message": user_message,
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


async def run_research(user_query: str):
    """运行研究任务"""
    print_banner()
    
    # 验证配置
    try:
        validate_config()
    except ValueError as e:
        print(f"❌ {e}")
        sys.exit(1)
    
    # 创建agent
    print("🔧 正在初始化研究助手...")
    agent = create_agent()
    
    # 创建初始状态
    initial_state = create_initial_state(user_query)
    
    print(f"\n📝 研究问题: {user_query}")
    print("\n🚀 开始执行研究任务...")
    print("=" * 70)
    
    try:
        # 执行研究任务
        result = await agent.ainvoke(initial_state)
        
        # 显示结果
        print("\n" + "=" * 70)
        print("✅ 研究任务执行完成！")
        print("=" * 70)
        
        print(f"\n📊 执行统计:")
        print(f"  - 执行步骤: {result.get('step', 'N/A')}")
        print(f"  - 研究计划任务数: {len(result.get('research_plan', []))}")
        print(f"  - 完成任务数: {len(result.get('completed_tasks', []))}")
        
        if result.get("report_markdown"):
            report_length = len(result['report_markdown'])
            print(f"\n📄 报告信息:")
            print(f"  - 报告长度: {report_length} 字符")
            
            if result.get("report_note_id"):
                print(f"  - 笔记ID: {result['report_note_id']}")
                print(f"  - 笔记路径: {result['report_note_path']}")
            
            # 显示报告预览
            print(f"\n📋 报告预览（前500字符）:")
            print("-" * 70)
            print(result['report_markdown'][:500])
            if report_length > 500:
                print("...")
            print("-" * 70)
        
        # 显示注意事项
        notices = result.get('notices', [])
        if notices:
            print(f"\nℹ️  执行日志:")
            for notice in notices:
                print(f"  - {notice}")
        
        return result
        
    except KeyboardInterrupt:
        print("\n\n⚠️  用户中断了研究任务")
        sys.exit(0)
    except Exception as e:
        print(f"\n❌ 执行过程中发生错误: {str(e)}")
        if settings.debug:
            import traceback
            traceback.print_exc()
        sys.exit(1)


async def interactive_mode():
    """交互式模式"""
    print_banner()
    print("💡 提示: 输入 'quit' 或 'exit' 退出程序\n")
    
    while True:
        try:
            user_input = input("🤔 您想了解什么: ").strip()
            
            if not user_input:
                print("⚠️  请输入您的问题")
                continue
            
            if user_input.lower() in ['quit', 'exit', 'q']:
                print("\n👋 再见！")
                break
            
            await run_research(user_input)
            print("\n" + "=" * 70 + "\n")
            
        except KeyboardInterrupt:
            print("\n\n👋 再见！")
            break
        except EOFError:
            print("\n\n👋 再见！")
            break


def main():
    """主函数"""
    import argparse
    
    parser = argparse.ArgumentParser(
        description=f"{settings.app_name} - 深度研究助手",
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    
    parser.add_argument(
        "query",
        nargs="?",
        help="研究问题（如果不提供，将进入交互式模式）"
    )
    
    parser.add_argument(
        "--interactive",
        "-i",
        action="store_true",
        help="进入交互式模式"
    )
    
    parser.add_argument(
        "--output",
        "-o",
        type=str,
        help="将报告保存到指定文件路径"
    )
    
    args = parser.parse_args()
    
    # 如果指定了交互式模式或没有提供查询，进入交互式模式
    if args.interactive or not args.query:
        asyncio.run(interactive_mode())
    else:
        # 执行单次研究任务
        result = asyncio.run(run_research(args.query))
        
        # 如果指定了输出文件，保存报告
        if args.output and result.get("report_markdown"):
            output_path = Path(args.output)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(result["report_markdown"])
            
            print(f"\n💾 报告已保存到: {output_path.absolute()}")


if __name__ == "__main__":
    main()
