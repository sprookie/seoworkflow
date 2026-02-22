---
name: social_media_campaign
description: Use this skill when the user wants to generate a week of social media posts from an uploaded material package (zip/tar.gz). The skill covers the full pipeline: extract archive → parse documents → extract brand context → generate posts → schedule to database.
license: MIT
metadata:
  author: seoworkflow
  version: "1.0"
allowed-tools: extract_archive, list_directory, read_file_content, parse_documents, generate_text_with_llm, save_posts_to_db, get_campaign_posts
---

# social_media_campaign

## 概述

本技能完成从素材包到社媒排期的全链路自动化。用户上传一个压缩包（含公司介绍、产品手册、品牌指南等文档），Agent 应自主完成解析、生成、存储三个阶段。

## 完整执行流程

### 第 1 步：解压素材包
调用 `extract_archive` 工具，传入压缩包的完整路径。
- 返回 JSON，取 `directory` 字段作为后续步骤的工作目录。

### 第 2 步：了解素材结构
调用 `list_directory` 列出解压目录的内容，判断文档分布情况。

### 第 3 步：批量解析文档
调用 `parse_documents` 工具，传入解压目录路径。
- 工具会批量处理 .docx / .pdf / .md / .txt / .html 文件并合并为纯文本。
- 若 `parse_documents` 未覆盖某些文件，可追加调用 `read_file_content` 单独读取。

### 第 4 步：提取品牌信息
使用 `generate_text_with_llm` 工具，构造以下 prompt 并调用：

```
请从以下文档内容中提取品牌信息，严格以 JSON 格式返回，不要输出其他内容：
{
  "brand_name": "品牌名称",
  "products": ["产品1", "产品2"],
  "brand_voice": "品牌语调（如：专业严谨/轻松活泼/简洁高效）",
  "target_audience": "目标受众描述",
  "value_proposition": "核心价值主张（一句话）",
  "key_messages": ["关键信息1", "关键信息2", "关键信息3"]
}

文档内容：
[第 3 步获取的 content 字段内容，最多 6000 字]
```

### 第 5 步：生成 7 条帖子
使用 `generate_text_with_llm` 工具，构造以下 prompt 并调用：

```
你是一位资深社媒内容策略师。根据以下品牌信息，为平台【{target_platforms}】生成 7 条高质量帖子，每天一条，从明天起连续 7 天发布。

品牌信息（JSON）：
{第 4 步提取的 JSON}

输出要求：
1. 7 条帖子覆盖不同主题：产品介绍、行业洞察、使用场景、客户价值、团队/文化、促销活动、互动问答
2. 严格按平台特性调整字数和风格（见下表）
3. 只输出 JSON 数组，不要输出其他内容：
[
  {
    "platform": "linkedin",
    "content": "帖子正文（含换行和 emoji）",
    "scheduled_at": "2026-02-23T10:00:00"
  },
  ...共 7 条
]

平台字数参考：
| 平台 | 建议字数 | 风格 |
|------|---------|------|
| linkedin | 500~800字 | 专业洞察，附 3~5 个话题标签 |
| twitter | 100字以内 | 简洁有力，附 1~2 个话题标签 |
| weibo | 120字以内 | 活泼，适量 emoji |
| wechat | 400~600字 | 故事性，有深度 |
| instagram | 150~300字 | 视觉感，标签丰富 |
```

### 第 6 步：保存帖子到数据库
调用 `save_posts_to_db` 工具：
- `posts_json`：第 5 步生成的 JSON 数组字符串
- `campaign_id`：用户指令中提供的 campaign_id（整数）

### 第 7 步：输出执行摘要
输出以下格式的完成报告：

```
✅ 任务完成

📁 素材解析：解析了 X 个文档文件
🏷️ 品牌：{brand_name}
📱 目标平台：{target_platforms}
📅 已排期：7 条帖子（{起始日期} ~ {结束日期}）
🆔 帖子 ID：[{id1}, {id2}, ...]
```

## 错误处理规范

- 若 `extract_archive` 失败，立即停止并报告具体错误原因
- 若 `parse_documents` 返回 `parsed_count: 0`，尝试用 `read_file_content` 读取单个文件
- 若 `generate_text_with_llm` 返回非 JSON 内容，重新调用并强调"只输出 JSON"
- 若 `save_posts_to_db` 失败，输出错误并跳过，不重试
- **严禁**伪造数据或跳过工具调用
