"""
社媒 Agent 仿真性能报告生成器（不调用真实 LLM）。

输出：
  tests/social_agent_perf_report.md
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from pathlib import Path
from typing import Dict, List

from test_social_agent_stress_sim import LoadProfile, run_simulation


SCENARIOS = [
    {"name": "S1-保守流量", "users": 20, "campaigns_per_user": 1, "max_parallel_agents": 4, "seed": 101},
    {"name": "S2-基线流量", "users": 50, "campaigns_per_user": 2, "max_parallel_agents": 8, "seed": 102},
    {"name": "S3-高峰流量", "users": 100, "campaigns_per_user": 2, "max_parallel_agents": 12, "seed": 103},
]


async def _run_matrix() -> List[Dict[str, float]]:
    rows: List[Dict[str, float]] = []
    profile = LoadProfile()
    for s in SCENARIOS:
        _, m = await run_simulation(
            users=s["users"],
            campaigns_per_user=s["campaigns_per_user"],
            max_parallel_agents=s["max_parallel_agents"],
            seed=s["seed"],
            profile=profile,
        )
        rows.append(
            {
                "name": s["name"],
                "campaign_count": m["campaign_count"],
                "peak_parallel": m["peak_parallel"],
                "total_elapsed_ms": m["total_elapsed_ms"],
                "avg_elapsed_ms": m["avg_elapsed_ms"],
                "p95_elapsed_ms": m["p95_elapsed_ms"],
                "total_tokens": m["total_tokens"],
                "avg_tokens_per_campaign": m["avg_tokens_per_campaign"],
                "est_cost_usd": m["est_cost_usd"],
            }
        )
    return rows


def _fmt_ms(v: float) -> str:
    return f"{v/1000:.2f}s"


def _fmt_int(v: float) -> str:
    return f"{int(round(v)):,}"


def _to_markdown(rows: List[Dict[str, float]]) -> str:
    lines = []
    lines.append("# Social Agent 仿真性能报告（无真实 LLM 调用）")
    lines.append("")
    lines.append(f"- 生成时间（UTC）：{datetime.utcnow().isoformat(timespec='seconds')}")
    lines.append("- 说明：该报告基于行为仿真，不代表真实线上绝对值，主要用于容量趋势与预算估算。")
    lines.append("")
    lines.append("| 场景 | Campaign数 | 峰值并发 | 总耗时 | 平均单任务耗时 | P95 单任务耗时 | 总Token | 单任务平均Token | 估算成本(USD) |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for r in rows:
        lines.append(
            f"| {r['name']} | {_fmt_int(r['campaign_count'])} | {_fmt_int(r['peak_parallel'])} | {_fmt_ms(r['total_elapsed_ms'])} | "
            f"{_fmt_ms(r['avg_elapsed_ms'])} | {_fmt_ms(r['p95_elapsed_ms'])} | {_fmt_int(r['total_tokens'])} | "
            f"{_fmt_int(r['avg_tokens_per_campaign'])} | {r['est_cost_usd']:.2f} |"
        )

    lines.append("")
    lines.append("## 结论建议")
    lines.append("")
    lines.append("- 并发能力：峰值并发与 `max_parallel_agents` 基本一致，仿真模型下具备并发处理能力。")
    lines.append("- 成本预算：成本近似与总 token 线性相关，建议按日 campaign 量设置 token 预算上限。")
    lines.append("- 容量规划：高峰场景建议优先扩并发工作池，并引入队列削峰（RQ/Celery）避免请求堆积。")
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    rows = asyncio.run(_run_matrix())
    md = _to_markdown(rows)
    out = Path(__file__).resolve().parent / "social_agent_perf_report.md"
    out.write_text(md, encoding="utf-8")
    print(md)
    print(f"\n[written] {out}")


if __name__ == "__main__":
    main()
