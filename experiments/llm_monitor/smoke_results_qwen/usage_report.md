# Token use of the monitoring and reflection agents (smoke run)

Scoring quarter: 19,421 episodes in 107 shards; call counts from replaying 907 episodes in 6 shards (deterministic monitor, no LLM).

| Cadence | Ask when | Agent calls per episode | Agent calls, full quarter |
|---|---|---|---|
| 15 min | every review with an open position | 376.7 | 7,316,578 |
| 15 min | some p_liq_24h >= 0.01 | 22.2 | 431,373 |
| 15 min | some p_liq_24h >= 0.05 | 3.7 | 72,502 |
| 120 min | every review with an open position | 46.2 | 896,920 |
| 120 min | some p_liq_24h >= 0.01 | 3.3 | 64,944 |
| 120 min | some p_liq_24h >= 0.05 | 1.6 | 31,647 |

## Monitoring agent, memory = none

24 calls, 24 answered; failures none.

| Per call | Mean | p90 |
|---|---|---|
| Input tokens | 3,048 | 3,794 |
| Output tokens | 233 | 268 |
| Model requests | 2.5 | |
| Tool calls | 3.5 | |

Tools used: {'portfolio': 24, 'market': 61, 'final_result': 24}

76% of input tokens were prompt-cache hits on DeepSeek; DeepSeek's own cost field averaged None USD per call.

| Model | USD per call, list price | USD per call, same cache hits | USD, full quarter: 120 min, every review | USD, full quarter: 120 min, p >= 0.01 |
|---|---|---|---|---|
| deepseek:deepseek-chat | 0.00054 | 0.00031 | 276 | 20 |
| openai:gpt-5-mini | 0.00123 | 0.00071 | 634 | 46 |
| openai:gpt-5 | 0.00614 | 0.00353 | 3,168 | 229 |
| anthropic:claude-haiku-5-5 | 0.00042 | 0.00021 | 191 | 14 |
| anthropic:claude-sonnet-5-5 | 0.00843 | 0.00402 | 3,605 | 261 |
| anthropic:claude-opus-5-5 | 0.01686 | 0.00804 | 7,211 | 522 |

## Monitoring agent, memory = raw

24 calls, 23 answered; failures {'UsageLimitExceeded': 1}.

| Per call | Mean | p90 |
|---|---|---|
| Input tokens | 6,017 | 6,782 |
| Output tokens | 301 | 358 |
| Model requests | 3.7 | |
| Tool calls | 4.7 | |

Tools used: {'portfolio': 23, 'memory_schema': 23, 'market': 23, 'memory_sql': 38, 'final_result': 23}

80% of input tokens were prompt-cache hits on DeepSeek; DeepSeek's own cost field averaged None USD per call.

| Model | USD per call, list price | USD per call, same cache hits | USD, full quarter: 120 min, every review | USD, full quarter: 120 min, p >= 0.01 |
|---|---|---|---|---|
| deepseek:deepseek-chat | 0.00098 | 0.00050 | 447 | 32 |
| openai:gpt-5-mini | 0.00211 | 0.00103 | 922 | 67 |
| openai:gpt-5 | 0.01053 | 0.00514 | 4,610 | 334 |
| anthropic:claude-haiku-5-5 | 0.00075 | 0.00032 | 288 | 21 |
| anthropic:claude-sonnet-5-5 | 0.01504 | 0.00594 | 5,328 | 386 |
| anthropic:claude-opus-5-5 | 0.03009 | 0.01188 | 10,656 | 772 |

## Monitoring agent, memory = reflected

24 calls, 24 answered; failures none.

| Per call | Mean | p90 |
|---|---|---|
| Input tokens | 6,724 | 8,528 |
| Output tokens | 346 | 450 |
| Model requests | 3.9 | |
| Tool calls | 4.9 | |

Tools used: {'portfolio': 24, 'memory_schema': 24, 'market': 24, 'memory_sql': 45, 'final_result': 24}

81% of input tokens were prompt-cache hits on DeepSeek; DeepSeek's own cost field averaged None USD per call.

| Model | USD per call, list price | USD per call, same cache hits | USD, full quarter: 120 min, every review | USD, full quarter: 120 min, p >= 0.01 |
|---|---|---|---|---|
| deepseek:deepseek-chat | 0.00110 | 0.00055 | 496 | 36 |
| openai:gpt-5-mini | 0.00237 | 0.00115 | 1,029 | 74 |
| openai:gpt-5 | 0.01186 | 0.00573 | 5,144 | 372 |
| anthropic:claude-haiku-5-5 | 0.00085 | 0.00035 | 318 | 23 |
| anthropic:claude-sonnet-5-5 | 0.01691 | 0.00656 | 5,879 | 426 |
| anthropic:claude-opus-5-5 | 0.03381 | 0.01311 | 11,759 | 851 |

## Reflection agent

6 calls, 4 answered; failures {'UsageLimitExceeded': 2}.

| Per call | Mean | p90 |
|---|---|---|
| Input tokens | 12,885 | 17,042 |
| Output tokens | 546 | 604 |
| Model requests | 7.5 | |
| Tool calls | 7.5 | |

Tools used: {'episode': 4, 'market': 5, 'memory_sql': 17, 'memory_schema': 4, 'final_result': 4}

83% of input tokens were prompt-cache hits on DeepSeek; DeepSeek's own cost field averaged None USD per call.

| Model | USD per call, list price | USD per call, same cache hits | USD, full quarter: 120 min, every review | USD, full quarter: 120 min, p >= 0.01 |
|---|---|---|---|---|
| deepseek:deepseek-chat | 0.00204 | 0.00097 | | |
| openai:gpt-5-mini | 0.00431 | 0.00191 | | |
| openai:gpt-5 | 0.02156 | 0.00954 | | |
| anthropic:claude-haiku-5-5 | 0.00156 | 0.00060 | | |
| anthropic:claude-sonnet-5-5 | 0.03122 | 0.01091 | | |
| anthropic:claude-opus-5-5 | 0.06245 | 0.02183 | | |

