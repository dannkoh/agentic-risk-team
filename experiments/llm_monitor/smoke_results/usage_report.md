# Token use of the monitoring and reflection agents (smoke run)

Scoring quarter: 19,162 episodes in 108 shards; call counts from replaying 739 episodes in 5 shards (deterministic monitor, no LLM).

| Cadence | Ask when | Agent calls per episode | Agent calls, full quarter |
|---|---|---|---|
| 15 min | every review with an open position | 363.7 | 6,969,938 |
| 15 min | some p_liq_24h >= 0.01 | 20.7 | 397,164 |
| 15 min | some p_liq_24h >= 0.05 | 3.1 | 60,338 |
| 120 min | every review with an open position | 44.5 | 853,344 |
| 120 min | some p_liq_24h >= 0.01 | 3.1 | 59,949 |
| 120 min | some p_liq_24h >= 0.05 | 1.4 | 27,719 |

## Monitoring agent, memory = none

12 calls, 12 answered; failures none.

| Per call | Mean | p90 |
|---|---|---|
| Input tokens | 3,247 | 4,134 |
| Output tokens | 219 | 236 |
| Model requests | 3.2 | |
| Tool calls | 2.8 | |

Tools used: {'portfolio': 12, 'market': 21, 'final_result': 12}

73% of input tokens were prompt-cache hits on DeepSeek; DeepSeek's own cost field averaged 0.00027 USD per call.

| Model | USD per call, list price | USD per call, same cache hits | USD, full quarter: 120 min, every review | USD, full quarter: 120 min, p >= 0.01 |
|---|---|---|---|---|
| deepseek:deepseek-chat | 0.00112 | 0.00064 | 550 | 39 |
| openai:gpt-5-mini | 0.00125 | 0.00072 | 612 | 43 |
| openai:gpt-5 | 0.00625 | 0.00359 | 3,059 | 215 |
| anthropic:claude-haiku-5-5 | 0.00043 | 0.00022 | 189 | 13 |
| anthropic:claude-sonnet-5-5 | 0.00868 | 0.00418 | 3,571 | 251 |
| anthropic:claude-opus-5-5 | 0.01737 | 0.00837 | 7,142 | 502 |

## Monitoring agent, memory = raw

12 calls, 12 answered; failures none.

| Per call | Mean | p90 |
|---|---|---|
| Input tokens | 9,376 | 13,258 |
| Output tokens | 548 | 715 |
| Model requests | 5.4 | |
| Tool calls | 7.2 | |

Tools used: {'portfolio': 12, 'memory_schema': 12, 'memory_sql': 47, 'market': 16, 'final_result': 12}

80% of input tokens were prompt-cache hits on DeepSeek; DeepSeek's own cost field averaged 0.00063 USD per call.

| Model | USD per call, list price | USD per call, same cache hits | USD, full quarter: 120 min, every review | USD, full quarter: 120 min, p >= 0.01 |
|---|---|---|---|---|
| deepseek:deepseek-chat | 0.00313 | 0.00163 | 1,391 | 98 |
| openai:gpt-5-mini | 0.00344 | 0.00175 | 1,491 | 105 |
| openai:gpt-5 | 0.01719 | 0.00873 | 7,454 | 524 |
| anthropic:claude-haiku-5-5 | 0.00121 | 0.00053 | 456 | 32 |
| anthropic:claude-sonnet-5-5 | 0.02423 | 0.00994 | 8,481 | 596 |
| anthropic:claude-opus-5-5 | 0.04845 | 0.01988 | 16,962 | 1,192 |

## Monitoring agent, memory = reflected

12 calls, 12 answered; failures none.

| Per call | Mean | p90 |
|---|---|---|
| Input tokens | 9,184 | 11,814 |
| Output tokens | 432 | 479 |
| Model requests | 4.8 | |
| Tool calls | 6.1 | |

Tools used: {'portfolio': 12, 'market': 17, 'memory_schema': 12, 'memory_sql': 32, 'final_result': 12}

73% of input tokens were prompt-cache hits on DeepSeek; DeepSeek's own cost field averaged 0.00065 USD per call.

| Model | USD per call, list price | USD per call, same cache hits | USD, full quarter: 120 min, every review | USD, full quarter: 120 min, p >= 0.01 |
|---|---|---|---|---|
| deepseek:deepseek-chat | 0.00295 | 0.00162 | 1,380 | 97 |
| openai:gpt-5-mini | 0.00316 | 0.00165 | 1,412 | 99 |
| openai:gpt-5 | 0.01580 | 0.00827 | 7,061 | 496 |
| anthropic:claude-haiku-5-5 | 0.00113 | 0.00053 | 454 | 32 |
| anthropic:claude-sonnet-5-5 | 0.02269 | 0.00998 | 8,516 | 598 |
| anthropic:claude-opus-5-5 | 0.04537 | 0.01996 | 17,032 | 1,197 |

## Reflection agent

6 calls, 6 answered; failures none.

| Per call | Mean | p90 |
|---|---|---|
| Input tokens | 29,442 | 54,158 |
| Output tokens | 806 | 1,029 |
| Model requests | 5.2 | |
| Tool calls | 7.3 | |

Tools used: {'episode': 6, 'memory_schema': 6, 'market': 6, 'memory_sql': 26, 'final_result': 6}

58% of input tokens were prompt-cache hits on DeepSeek; DeepSeek's own cost field averaged 0.00238 USD per call.

| Model | USD per call, list price | USD per call, same cache hits | USD, full quarter: 120 min, every review | USD, full quarter: 120 min, p >= 0.01 |
|---|---|---|---|---|
| deepseek:deepseek-chat | 0.00884 | 0.00541 | | |
| openai:gpt-5-mini | 0.00897 | 0.00512 | | |
| openai:gpt-5 | 0.04486 | 0.02559 | | |
| anthropic:claude-haiku-5-5 | 0.00335 | 0.00181 | | |
| anthropic:claude-sonnet-5-5 | 0.06694 | 0.03439 | | |
| anthropic:claude-opus-5-5 | 0.13388 | 0.06878 | | |

