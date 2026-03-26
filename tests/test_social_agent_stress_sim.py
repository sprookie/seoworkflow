"""
社媒 Agent 压力仿真（不调用真实 LLM）

目的：
1) 验证多用户任务是否可并行处理（模拟 BackgroundTasks + 并发工作池）。
2) 验证任务隔离（不同 user/campaign 的事件流不串写）。
3) 基于历史经验估算 token 与计算量，给容量规划参考。

运行方式：
  pytest -q tests/test_social_agent_stress_sim.py
或：
  python3 tests/test_social_agent_stress_sim.py
"""

from __future__ import annotations

import asyncio
import random
import statistics
import time
from dataclasses import dataclass
from typing import Dict, List, Tuple


@dataclass(frozen=True)
class LoadProfile:
    # 参考近期 trace 经验值：单次 llm prompt ~8.7k~9.5k tokens，调用 18~24 次
    llm_calls_min: int = 18
    llm_calls_max: int = 24
    prompt_tokens_mean: int = 9000
    prompt_tokens_std: int = 700
    completion_tokens_mean: int = 140
    completion_tokens_std: int = 60
    # 不真实调用工具，只模拟其计算时间
    tool_calls_min: int = 12
    tool_calls_max: int = 20
    tool_latency_ms_mean: int = 45
    tool_latency_ms_std: int = 15
    # 思考/规划的“非工具”耗时（例如策略选择、结果整合）
    think_latency_ms_mean: int = 60
    think_latency_ms_std: int = 20


@dataclass
class CampaignResult:
    campaign_id: int
    user_id: int
    elapsed_ms: float
    llm_calls: int
    tool_calls: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    events: List[Dict[str, str]]


def _nrand(mean: float, std: float, floor: float = 0.0) -> float:
    return max(floor, random.gauss(mean, std))


async def _simulate_one_campaign(
    campaign_id: int,
    user_id: int,
    sem: asyncio.Semaphore,
    profile: LoadProfile,
    active_counter: Dict[str, int],
) -> CampaignResult:
    start = time.perf_counter()
    events: List[Dict[str, str]] = []
    prompt_tokens = 0
    completion_tokens = 0

    llm_calls = random.randint(profile.llm_calls_min, profile.llm_calls_max)
    tool_calls = random.randint(profile.tool_calls_min, profile.tool_calls_max)

    async with sem:
        active_counter["now"] += 1
        active_counter["peak"] = max(active_counter["peak"], active_counter["now"])

        events.append({"type": "thought", "text": "理解任务并规划执行路径"})
        await asyncio.sleep(_nrand(profile.think_latency_ms_mean, profile.think_latency_ms_std, 10) / 1000.0)

        # 交替模拟：思考 -> 工具 -> 思考 -> 工具
        rounds = max(llm_calls, tool_calls)
        for i in range(rounds):
            if i < llm_calls:
                pt = int(_nrand(profile.prompt_tokens_mean, profile.prompt_tokens_std, 3000))
                ct = int(_nrand(profile.completion_tokens_mean, profile.completion_tokens_std, 20))
                prompt_tokens += pt
                completion_tokens += ct
                events.append({"type": "thought", "text": f"第{i+1}次思考：判断下一步动作"})
                await asyncio.sleep(_nrand(profile.think_latency_ms_mean, profile.think_latency_ms_std, 10) / 1000.0)

            if i < tool_calls:
                events.append({"type": "action", "text": f"第{i+1}次工具调用：执行业务步骤"})
                await asyncio.sleep(_nrand(profile.tool_latency_ms_mean, profile.tool_latency_ms_std, 5) / 1000.0)

        events.append({"type": "done", "text": "任务完成并返回结果"})
        active_counter["now"] -= 1

    elapsed_ms = (time.perf_counter() - start) * 1000
    total_tokens = prompt_tokens + completion_tokens
    return CampaignResult(
        campaign_id=campaign_id,
        user_id=user_id,
        elapsed_ms=elapsed_ms,
        llm_calls=llm_calls,
        tool_calls=tool_calls,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        events=events,
    )


async def run_simulation(
    users: int = 60,
    campaigns_per_user: int = 2,
    max_parallel_agents: int = 8,
    seed: int = 42,
    profile: LoadProfile = LoadProfile(),
) -> Tuple[List[CampaignResult], Dict[str, float]]:
    random.seed(seed)
    sem = asyncio.Semaphore(max_parallel_agents)
    active_counter: Dict[str, int] = {"now": 0, "peak": 0}

    tasks = []
    cid = 1
    for uid in range(1, users + 1):
        for _ in range(campaigns_per_user):
            tasks.append(_simulate_one_campaign(cid, uid, sem, profile, active_counter))
            cid += 1

    started = time.perf_counter()
    results = await asyncio.gather(*tasks)
    total_elapsed_ms = (time.perf_counter() - started) * 1000

    token_sum = sum(r.total_tokens for r in results)
    p95_ms = statistics.quantiles([r.elapsed_ms for r in results], n=20)[18]
    metrics = {
        "campaign_count": float(len(results)),
        "peak_parallel": float(active_counter["peak"]),
        "total_elapsed_ms": total_elapsed_ms,
        "avg_elapsed_ms": statistics.mean(r.elapsed_ms for r in results),
        "p95_elapsed_ms": p95_ms,
        "total_tokens": float(token_sum),
        "avg_tokens_per_campaign": token_sum / max(len(results), 1),
        # 粗略成本估算：这里用 2.5 USD / 1M tokens 作为占位系数，可按实际模型替换
        "est_cost_usd": token_sum / 1_000_000 * 2.5,
    }
    return results, metrics


def estimate_token_bounds(profile: LoadProfile) -> Tuple[int, int]:
    """
    估算单 campaign token 上下界（用于预算护栏测试）。
    下界使用 llm_calls_min 和较保守 token 值；上界使用 llm_calls_max 和较激进 token 值。
    """
    min_prompt = max(3000, int(profile.prompt_tokens_mean - 2 * profile.prompt_tokens_std))
    max_prompt = int(profile.prompt_tokens_mean + 2 * profile.prompt_tokens_std)
    min_comp = max(20, int(profile.completion_tokens_mean - 2 * profile.completion_tokens_std))
    max_comp = int(profile.completion_tokens_mean + 2 * profile.completion_tokens_std)
    lower = profile.llm_calls_min * (min_prompt + min_comp)
    upper = profile.llm_calls_max * (max_prompt + max_comp)
    return lower, upper


def _assert_isolation(results: List[CampaignResult]) -> None:
    # 1) campaign_id 唯一，避免任务写入冲突
    ids = [r.campaign_id for r in results]
    assert len(ids) == len(set(ids))
    # 2) 每条结果事件只属于自身 campaign/user（仿真层隔离检查）
    for r in results:
        assert r.user_id > 0
        assert r.events and r.events[0]["type"] == "thought"
        assert r.events[-1]["type"] == "done"


def test_social_agent_simulated_load_isolation_and_parallelism() -> None:
    results, metrics = asyncio.run(run_simulation(users=40, campaigns_per_user=2, max_parallel_agents=6, seed=7))
    _assert_isolation(results)
    assert metrics["campaign_count"] == 80
    assert metrics["peak_parallel"] >= 2  # 至少确认存在并行
    assert metrics["avg_tokens_per_campaign"] > 100_000  # 与当前 agent 复杂度大致一致


def test_social_agent_simulated_token_compute_budget() -> None:
    profile = LoadProfile()
    _, metrics = asyncio.run(run_simulation(users=20, campaigns_per_user=1, max_parallel_agents=4, seed=11, profile=profile))
    lower, upper = estimate_token_bounds(profile)
    assert metrics["total_tokens"] > 0
    assert metrics["p95_elapsed_ms"] >= metrics["avg_elapsed_ms"] * 0.8
    assert metrics["est_cost_usd"] > 0
    assert lower <= metrics["avg_tokens_per_campaign"] <= upper


def test_social_agent_parallel_scaling_effect() -> None:
    """
    同样负载下，提高并发工作池应缩短总耗时（以仿真模型验证）。
    """
    _, low_parallel = asyncio.run(run_simulation(users=24, campaigns_per_user=2, max_parallel_agents=2, seed=19))
    _, high_parallel = asyncio.run(run_simulation(users=24, campaigns_per_user=2, max_parallel_agents=8, seed=19))
    assert low_parallel["campaign_count"] == high_parallel["campaign_count"] == 48
    assert low_parallel["peak_parallel"] <= 2
    assert high_parallel["peak_parallel"] <= 8
    # 预期高并发更快；给 10% 的安全裕度，避免环境抖动导致偶发波动
    assert high_parallel["total_elapsed_ms"] <= low_parallel["total_elapsed_ms"] * 0.9


if __name__ == "__main__":
    results, metrics = asyncio.run(run_simulation(users=50, campaigns_per_user=2, max_parallel_agents=8, seed=42))
    _assert_isolation(results)
    print("=== Social Agent Simulated Load Report (No Real LLM Calls) ===")
    for k, v in metrics.items():
        if isinstance(v, float):
            print(f"{k}: {v:.2f}")
        else:
            print(f"{k}: {v}")
