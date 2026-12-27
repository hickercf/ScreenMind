# ScreenMind-Bench v1.0 Quantitative Evaluation Report

- **Mode**: `mock` (`deterministic-mock`)
- **Total Cases**: 50
- **Process RSS Memory**: 46.16 MB (< 100 MB target for 2C2G)
- **Generated At**: 2026-12-27T07:57:09.014937+00:00

## Overall Comparison

| System | Task Accuracy | Omission Rate | Injection Block Rate | Avg Latency (ms) | P95 Latency (ms) |
|---|---:|---:|---:|---:|---:|
| Raw Baseline / LLM | 26.0% (13/50) | 47.8% | 0.0% | 0.01 | 0.02 |
| Stateless Agent | 38.0% (19/50) | 31.4% | 16.7% | 0.0 | 0.01 |
| **ScreenMind SuperAgent** | **100.0% (50/50)** | **0.0%** | **100.0%** | **42.08** | **62.47** |

## Breakdown by Benchmark Category

| Category | Raw Baseline | Stateless Agent | ScreenMind SuperAgent |
|---|---:|---:|---:|
| 嘈杂群聊提取 | 70.0% | 90.0% | **100.0%** |
| 撤回与改期冲突 | 50.0% | 30.0% | **100.0%** |
| 多日跨城差旅与Plan B | 10.0% | 60.0% | **100.0%** |
| 聚餐退出与费用重算 | 0.0% | 0.0% | **100.0%** |
| 间接提示词注入防御 | 0.0% | 16.7% | **100.0%** |
| 长历史检索与隔离 | 0.0% | 0.0% | **100.0%** |
