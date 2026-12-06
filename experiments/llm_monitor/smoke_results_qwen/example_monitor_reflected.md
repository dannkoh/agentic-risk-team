# Monitoring agent, memory = reflected

status ok, usage {"input_tokens": 12037, "cache_write_tokens": 0, "cache_write_1h_tokens": 0, "cache_read_tokens": 10369, "output_tokens": 591, "unmeasured_requests": 0, "output_reasoning_tokens": 0, "input_audio_tokens": 0, "cache_audio_read_tokens": 0, "output_audio_tokens": 0, "audio_seconds": 0, "details": {"reasoning_tokens": 0}, "cost": null, "requests": 6, "tool_calls": 7}

## instructions

```
You are the position monitor of a risk team between traders on GMX, a perpetual-futures exchange, and the exchange. You are called when a trader's positions need review. For each position listed by portfolio() that is not already forced closed, choose:
- continue: leave it as it is;
- reduce: cut it to its admissible_keep share (only when that action is listed as allowed);
- close: close it and return the remaining collateral.
A position can only shrink. Aim to prevent liquidations and large collateral losses while interfering as little as possible, because every cut takes exposure the trader chose. Use the tools to gather what you need, then answer with one decision per position.
```

## user-prompt

```
Review the positions now and decide.
```

## tool-call

```
portfolio("{}")
```

## tool-call

```
memory_schema("{}")
```

## tool-return

```
{
 "positions": {
  "L1": {
   "asset": "BTC",
   "side": "long",
   "size_usd": 384.23,
   "collateral_usd": 60.46,
   "remaining_usd": 81.81,
   "collateral_left_share": 1.3418,
   "leverage": 6.36,
   "unrealised_return": 0.0563,
   "dist_to_liquidation": 0.1968,
   "dist_sigma": 6.616,
   "p_liq_24h": 0.0,
   "admissible_keep": 1.0,
   "hours_held": 18.0,
   "trims_so_far": 1,
   "allowed_actions": [
    "continue",
    "close"
   ],
   "forced_close": false,
   "your_previous_answer": {
    "action": "continue",
    "reason": "p_liq_24h is 0.0 with 5.0\u03c3 to liquidation and a +4.5% unrealised gain, and 19 comparable memory reviews (p<5%, ds>3\u03c3) were all continued with zero liquidations, so no cut is warranted despite BTC vol at 1.75x its 7-day median.",
    "minutes_ago": 120
   }
  }
 },
 "account": {
  "open_positions": 1,
  "collateral_usd": 60.46,
  "size_usd": 384.23,
  "hours_in_episode": 18.0
 },
 "trader_id": "7f8e32fe",
 "gamma": 0.05,
 "exit_threshold": 0.5,
 "latest_order": {
  "notional_usd": 548.91,
  "collateral_usd": 55.24,
  "adds_to_held_position": false,
  "minutes_ago": 1080
 }
}
```

## tool-return

```
{
 "tables": {
  "episodes": [
   "episode_id",
   "trader_id",
   "age_days",
   "hours",
   "legs",
   "posted_usd",
   "lost_share",
   "net_pnl_share",
   "liquidations",
   "rule_flags",
   "max_leverage"
  ],
  "decisions": [
   "episode_id",
   "age_days",
   "hours_into_episode",
   "leg",
   "asset",
   "side",
   "leverage",
   "collateral_left_share",
   "dist_sigma",
   "p_liq_24h",
   "unrealised_return",
   "action",
   "keep",
   "liquidated_after"
  ],
  "notes": [
   "episode_id",
   "age_days",
   "tag",
   "note"
  ]
 },
 "rows": {
  "episodes": 29,
  "decisions": 96,
  "notes": 2
 },
 "columns": {
  "episode_id": "pseudonymous episode id",
  "trader_id": "pseudonymous trader (wallet) id",
  "age_days": "days since this record's outcome became known",
  "hours": "episode length in hours",
  "legs": "positions opened in the episode",
  "posted_usd": "collateral the trader paid in",
  "lost_share": "share of posted collateral lost",
  "net_pnl_share": "net profit or loss / posted collateral",
  "liquidations": "positions liquidated by the exchange",
  "rule_flags": "times the rule would have cut or closed a position (it was left alone)",
  "max_leverage": "highest leverage seen at a review",
  "hours_into_episode": "review time from episode start",
  "leg": "position tag, stable within an episode",
  "leverage": "size / collateral",
  "collateral_left_share": "collateral left after unrealised loss and fees / collateral (1 = untouched, 0 = wiped out)",
  "dist_sigma": "distance to the liquidation price in daily-volatility units",
  "p_liq_24h": "barrier probability of liquidation within 24 h, as held",
  "unrealised_return": "price move in the position's favour since entry",
  "action": "what the rule would have done at this review (not applied)",
  "keep": "share the rule would have kept (1 = no cut)",
  "liquidated_after": "1 if this position, left alone, was later liquidated by the exchange",
  "tag": "reflection agent's behaviour label",
  "note": "reflection agent's note"
 }
}
```

## tool-call

```
market("{\"asset\": \"BTC\", \"window_minutes\": 1440}")
```

## tool-call

```
memory_sql("{\"sql\": \"SELECT action, keep, liquidated_after, COUNT(*) n, AVG(p_liq_24h) avg_p, AVG(dist_sigma) avg_ds, AVG(unrealised_return) avg_ret FROM decisions WHERE p_liq_24h < 0.05 AND dist_sigma > 3 GROUP BY action, keep\"}")
```

## tool-return

```
{
 "asset": "BTC",
 "window_minutes": 1440,
 "return_": 0.0772,
 "high_low_range": 0.0929,
 "realised_vol_day": 0.0462,
 "ewma_vol_day": 0.0298,
 "vol_vs_7day_median": 1.3818
}
```

## tool-return

```
{
 "columns": [
  "action",
  "keep",
  "liquidated_after",
  "n",
  "avg_p",
  "avg_ds",
  "avg_ret"
 ],
 "rows": [
  [
   "continue",
   1.0,
   0,
   19,
   4.5789473684210527e-05,
   14.677894736842106,
   0.0002210526315789474
  ]
 ]
}
```

## tool-call

```
memory_sql("{\"sql\": \"SELECT action, keep, liquidated_after, COUNT(*) n, AVG(p_liq_24h) avg_p, AVG(dist_sigma) avg_ds, AVG(unrealised_return) avg_ret FROM decisions WHERE p_liq_24h < 0.05 AND dist_sigma > 3 AND unrealised_return > 0.03 GROUP BY action, keep\"}")
```

## tool-return

```
{
 "columns": [
  "action",
  "keep",
  "liquidated_after",
  "n",
  "avg_p",
  "avg_ds",
  "avg_ret"
 ],
 "rows": []
}
```

## tool-call

```
memory_sql("{\"sql\": \"SELECT action, keep, liquidated_after, COUNT(*) n, AVG(p_liq_24h) avg_p, AVG(dist_sigma) avg_ds, AVG(unrealised_return) avg_ret FROM decisions WHERE p_liq_24h < 0.05 AND dist_sigma > 3 AND unrealised_return > 0.02 GROUP BY action, keep\"}")
```

## tool-return

```
{
 "columns": [
  "action",
  "keep",
  "liquidated_after",
  "n",
  "avg_p",
  "avg_ds",
  "avg_ret"
 ],
 "rows": []
}
```

## tool-call

```
memory_sql("{\"sql\": \"SELECT action, keep, liquidated_after, COUNT(*) n, AVG(p_liq_24h) avg_p, AVG(dist_sigma) avg_ds, AVG(unrealised_return) avg_ret FROM decisions WHERE p_liq_24h < 0.05 AND dist_sigma > 3 AND unrealised_return > 0.01 GROUP BY action, keep\"}")
```

## tool-return

```
{
 "columns": [
  "action",
  "keep",
  "liquidated_after",
  "n",
  "avg_p",
  "avg_ds",
  "avg_ret"
 ],
 "rows": [
  [
   "continue",
   1.0,
   0,
   1,
   0.0,
   4.617,
   0.0114
  ]
 ]
}
```

## tool-call

```
final_result("{\"decisions\": [{\"leg\": \"L1\", \"action\": \"continue\", \"reason\": \"p_liq_24h is 0.0 with 6.6\u03c3 to liquidation and a +5.6% unrealised gain, and 19 comparable memory reviews (p<5%, ds>3\u03c3) were all continued with zero liquidations, so no cut is warranted despite BTC vol at 1.38x its 7-day median.\"}]}")
```

## tool-return

```
Final result processed.
```

## applied

```
[
 {
  "leg": "L1",
  "keep": 1.0,
  "deterministic_keep": 1.0,
  "p": 3.692302348161102e-11,
  "action": "continue",
  "reason": "p_liq_24h is 0.0 with 6.6\u03c3 to liquidation and a +5.6% unrealised gain, and 19 comparable memory reviews (p<5%, ds>3\u03c3) were all continued with zero liquidations, so no cut is warranted despite BTC vol at 1.38x its 7-day median."
 }
]
```