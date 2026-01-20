# DeepResearchAgent - 深度研究助手

> 基于LangGraph框架的深度研究工具

## 📝 项目简介

DeepResearchAgent是一个智能化的深度研究助手，能够自动完成从问题理解、研究规划、信息收集到报告生成的完整研究流程。

### ✨ 核心功能

- ✅ 自动化深度研究流程，减少人工研究时间
- ✅ 智能分解复杂研究问题为可执行的原子化研究任务
- ✅ 并发执行多个研究任务，提高研究效率
- ✅ 结合多个搜索引擎，实现可降级搜索
- ✅ 通过NoteTool实现研究进度持久化
- ✅ 自动生成Markdown格式的研究报告

## 🛠️ 技术栈

- LangGraph框架(StateGraph)
- LangChain框架(Core)
- Pydantic(数据验证配置管理)
- Tavily,SerpAPI,DucDuckGo(Search API)
- DashScope(deepseek-v3.2)

## 🚀 快速开始

### 安装依赖

```bash
# 进入backend目录
cd backend

# 安装核心依赖
pip install -r requirements.txt
```

### 配置环境参数

在 `backend/app` 目录下创建 `.env` 文件

### 运行项目

```bash
# 从backend目录运行
cd backend
python -m app.main
```

## 📖 使用示例

### 示例1: 基础研究

```bash
python -m app.main "分析《Battlefield 6》在2025年发布后的玩家口碑"
```

**执行流程：**
1. 查询解析：理解问题，提取关键信息
2. 研究规划：生成多个研究任务（如：玩家评价、技术分析、媒体评测等）
3. 任务执行：并发执行所有研究任务
4. 报告生成：整合结果，生成完整报告

**输出：**
- 研究报告（Markdown格式）
- 研究笔记（保存在 `research_notes/` 目录）
- 执行统计和日志

## 🎯 项目亮点

- **模块化设计**：四个独立的子图节点，职责清晰，易于维护和扩展
- **异步并发执行**：根据优先级并发执行研究任务，大幅提升研究效率
- **智能任务分解**：自动将复杂问题分解为多个可执行的研究任务
- **多搜索后端支持**：支持Tavily、SerpAPI、DuckDuckGo等多种搜索后端
- **结构化输出**：自动生成包含元数据、参考文献的完整研究报告
- **笔记管理**：自动保存研究笔记，支持后续查阅和管理

## 📊 架构设计

### 工作流程图

```
用户查询
  ↓
[QueryParser] 查询解析 → 结构化查询
  ↓
[Planner] 研究规划 → 研究任务列表
  ↓
[Executor] 任务执行 → 并发执行所有任务
  ├─ Task 1 (priority: 1)
  ├─ Task 2 (priority: 2)
  └─ Task N (priority: N)
  ↓
[Reporter] 报告生成 → 最终研究报告
```

### 核心模块

- **agents/agent.py**: 总体Agent，整合四个子图节点
- **nodes/query_parser.py**: 查询解析子图
- **nodes/planner.py**: 研究规划子图
- **nodes/executor.py**: 任务执行子图
- **nodes/reporter.py**: 报告生成子图
- **tools/search.py**: 搜索工具（支持多后端）
- **tools/note_tool.py**: 笔记管理工具

## 🔮 未来计划

- [ ] 添加Reflection模块, 实现信息校验和循环研究功能
- [ ] 添加Web界面，提供可视化研究管理
- [ ] 支持Human in loop
- [ ] 优化LLM调用，减少token消耗
- [ ] 支持RAG功能，调用本地资料及多种研究方法

## 🤝 贡献指南

欢迎提出Issue和Pull Request！

## 📄 许可证

MIT License

## 👤 作者

- GitHub: [@Niddhog08](https://github.com/Niddhog08)
- Email: Ceasarehk@gamil.com

## 🙏 致谢

感谢Datawhale社区和Hello-Agents项目！
