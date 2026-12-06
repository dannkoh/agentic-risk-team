# Monitoring agent, reflected memory, a risky review (reduce)

status ok, usage {"input_tokens": 25386, "cache_write_tokens": 0, "cache_write_1h_tokens": 0, "cache_read_tokens": 22016, "output_tokens": 1250, "unmeasured_requests": 0, "output_reasoning_tokens": 0, "input_audio_tokens": 0, "cache_audio_read_tokens": 0, "output_audio_tokens": 0, "audio_seconds": 0, "details": {"prompt_cache_hit_tokens": 22016, "prompt_cache_miss_tokens": 3370}, "cost": "0.001321548", "requests": 9, "tool_calls": 13}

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

## tool-return

```
{
 "positions": {
  "L4": {
   "asset": "BTC",
   "side": "long",
   "size_usd": 328566.33,
   "collateral_usd": 13118.11,
   "remaining_usd": 14346.28,
   "collateral_left_share": 1.0913,
   "leverage": 25.05,
   "unrealised_return": 0.0044,
   "dist_to_liquidation": 0.0385,
   "dist_sigma": 0.98,
   "p_liq_24h": 0.32687,
   "admissible_keep": 0.5,
   "hours_held": 1.57,
   "trims_so_far": 0,
   "allowed_actions": [
    "continue",
    "reduce",
    "close"
   ],
   "forced_close": false
  }
 },
 "account": {
  "open_positions": 1,
  "collateral_usd": 13118.11,
  "size_usd": 328566.33,
  "hours_in_episode": 26.0
 },
 "gamma": 0.05,
 "exit_threshold": 0.5,
 "latest_order": {
  "notional_usd": 328566.33,
  "collateral_usd": 13352.89,
  "adds_to_held_position": false,
  "minutes_ago": 94
 }
}
```

## tool-call

```
market("{\"asset\": \"BTC\", \"window_minutes\": 60}")
```

## tool-call

```
market("{\"asset\": \"BTC\", \"window_minutes\": 1440}")
```

## tool-call

```
memory_schema("{}")
```

## tool-return

```
{
 "asset": "BTC",
 "window_minutes": 60,
 "return_": 0.0087,
 "high_low_range": 0.0135,
 "realised_vol_day": 0.0374,
 "ewma_vol_day": 0.0393,
 "vol_vs_7day_median": 2.1658
}
```

## tool-return

```
{
 "asset": "BTC",
 "window_minutes": 1440,
 "return_": -0.0117,
 "high_low_range": 0.0431,
 "realised_vol_day": 0.0331,
 "ewma_vol_day": 0.0393,
 "vol_vs_7day_median": 2.1658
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
   "interventions",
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
  "episodes": 118,
  "decisions": 24163,
  "notes": 3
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
  "interventions": "monitor reductions and closes",
  "max_leverage": "highest leverage seen at a review",
  "hours_into_episode": "review time from episode start",
  "leg": "position tag, stable within an episode",
  "leverage": "size / collateral",
  "collateral_left_share": "collateral left after unrealised loss and fees / collateral (1 = untouched, 0 = wiped out)",
  "dist_sigma": "distance to the liquidation price in daily-volatility units",
  "p_liq_24h": "barrier probability of liquidation within 24 h, as held",
  "unrealised_return": "price move in the position's favour since entry",
  "action": "reference monitor action at this review",
  "keep": "share of the position kept (1 = no cut)",
  "liquidated_after": "1 if this position was later liquidated by the exchange",
  "tag": "reflection agent's behaviour label",
  "note": "reflection agent's note"
 }
}
```

## tool-call

```
memory_sql("{\"sql\": \"SELECT action, COUNT(*) n, SUM(liquidated_after) liq, AVG(keep) avg_keep, AVG(p_liq_24h) avg_p FROM decisions WHERE dist_sigma < 1.5 GROUP BY action\"}")
```

## tool-call

```
memory_sql("{\"sql\": \"SELECT CASE WHEN p_liq_24h<0.1 THEN 'a<10%' WHEN p_liq_24h<0.2 THEN 'b10-20' WHEN p_liq_24h<0.35 THEN 'c20-35' WHEN p_liq_24h<0.5 THEN 'd35-50' ELSE 'e>50' END bucket, action, COUNT(*) n, ROUND(AVG(liquidated_after),3) liq, ROUND(AVG(keep),2) keep, ROUND(AVG(dist_sigma),2) ds FROM decisions WHERE leverage>=15 GROUP BY bucket, action\"}")
```

## tool-return

```
{
 "columns": [
  "action",
  "n",
  "liq",
  "avg_keep",
  "avg_p"
 ],
 "rows": [
  [
   "close",
   7,
   0,
   0.0,
   0.9041357142857143
  ],
  [
   "reduce",
   44,
   0,
   0.3068181818181818,
   0.5618252272727273
  ]
 ]
}
```

## tool-return

```
{
 "columns": [
  "bucket",
  "action",
  "n",
  "liq",
  "keep",
  "ds"
 ],
 "rows": [
  [
   "a<10%",
   "continue",
   345,
   0.0,
   1.0,
   4.03
  ],
  [
   "a<10%",
   "reduce",
   13,
   0.0,
   0.88,
   1.81
  ],
  [
   "b10-20",
   "reduce",
   11,
   0.0,
   0.76,
   1.53
  ],
  [
   "c20-35",
   "reduce",
   2,
   0.0,
   0.55,
   1.18
  ],
  [
   "d35-50",
   "reduce",
   5,
   0.0,
   0.34,
   0.77
  ],
  [
   "e>50",
   "close",
   7,
   0.0,
   0.0,
   0.12
  ],
  [
   "e>50",
   "reduce",
   27,
   0.0,
   0.17,
   0.35
  ]
 ]
}
```

## tool-call

```
memory_sql("{\"sql\": \"SELECT action, COUNT(*) n, ROUND(AVG(lost_share),3) lost, ROUND(AVG(net_pnl_share),3) pnl, ROUND(AVG(interventions),2) iv, ROUND(AVG(liquidations),2) liq FROM episodes GROUP BY action\"}")
```

## tool-call

```
memory_sql("{\"sql\": \"SELECT * FROM notes LIMIT 5\"}")
```

## tool-return

```
{
 "error": "no such column: action"
}
```

## tool-return

```
{
 "columns": [
  "episode_id",
  "age_days",
  "tag",
  "note"
 ],
 "rows": [
  [
   "037276cf",
   47.4,
   "extreme_leverage_reduced_then_held_into_drift",
   "Opened a single ETH long at ~99.7x leverage, where p_liq_24h was 0.90 and distance to liquidation only 0.12 daily sigma; the monitor's one intervention cut it to 0.1 (leverage 10.73, p_liq 0.007) and the position was never liquidated. The trader then held that residual 10.73x long for the remaining ~2.5 h through unrealised losses (to -0.0077), ending the episode at -0.196 of posted collateral, the worst loss_share among 77 recorded episodes (mean 0.035). Across memory, episodes reaching 99x+ average lost_share 0.162 and net -0.130 versus 0.008/+0.002 for episodes capped below 5x, so the damage traces to the initial sizing, not the holding. A future monitor should treat any leverage near 100x as a near-certain-liquidation setup rather than a borderline one, and afterwards watch for a trader who keeps a decelerated position open through a one-sided ETH move (-3.4% over the last day, realised vol 3.7%/day) instead of closing it."
  ],
  [
   "03f24c6c",
   84.0,
   "patient_low_leverage_hold_to_profit",
   "This episode (03f24c6c) ran about 103 hours with 2 legs and $11,217 posted, max leverage 1.58, no liquidations and no interventions, ending +7.0% net (lost_share 0.16%). Every one of the 1,031 monitor decisions in memory was 'continue' and none were followed by liquidation, with average distance-to-trigger ~19.8 sigma. Context: BTC was down 7.1% over the last 7 days with range 15.7% and daily vol ~3.5%, 1.35x its 7-day median, so the gain came in a falling, elevated-vol tape. Across 39 memory episodes the average net is -0.5% and only one other episode exceeded +5%, so this is an outlier, not a pattern. A future monitor should not treat the low leverage and small losses as blanket safety: keep tracking leverage and liquidation distance, since comparable low-leverage episodes are available only for this single trader."
  ],
  [
   "066976bd",
   90.2,
   "brief_two_leg_scalp_small_loss",
   "Episode 066976bd lasted only 0.07 h (about 4 minutes) and opened 2 legs on $63.54 of posted collateral, losing 1.09% of it (net_pnl_share -0.0109) with no liquidations and no monitor interventions. All 17 decision records in memory belong to other episodes, so this episode has zero review snapshots: leverage, distance to liquidation and collateral-left are unknown, which is why it cannot be described as either a de-risking or an add-to-losers case. This trader (c6aed4bf) has no earlier episode in memory, so there is no history to compare; the population average episode is also very short (0.095 h) with 1.11 legs and small losses (avg net -0.35% of collateral), and across all 19 episodes there are zero liquidations and zero interventions. Next time, a monitor should capture at least one review snapshot for very short, multi-leg episodes like this one so the risk path can be judged; with no snapshots, the only actionable fact is the small realised loss and the absence of any exchange liquidation."
  ]
 ]
}
```

## tool-call

```
memory_sql("{\"sql\": \"SELECT tag, COUNT(*) n, ROUND(AVG(lost_share),3) lost, ROUND(AVG(net_pnl_share),3) pnl, ROUND(AVG(interventions),2) iv, ROUND(AVG(max_leverage),1) lev, ROUND(AVG(hours),1) h FROM episodes GROUP BY tag ORDER BY n DESC LIMIT 15\"}")
```

## tool-return

```
{
 "error": "no such column: tag"
}
```

## tool-call

```
memory_sql("{\"sql\": \"SELECT CASE WHEN max_leverage>=25 THEN 'a25+' WHEN max_leverage>=10 THEN 'b10-25' WHEN max_leverage>=5 THEN 'c5-10' ELSE 'd<5' END b, COUNT(*) n, ROUND(AVG(lost_share),3) lost, ROUND(AVG(net_pnl_share),3) pnl, ROUND(AVG(interventions),2) iv, ROUND(AVG(hours),2) h FROM episodes GROUP BY b\"}")
```

## tool-call

```
memory_sql("{\"sql\": \"SELECT action, keep, COUNT(*) n, ROUND(AVG(liquidated_after),3) liq, ROUND(AVG(unrealised_return),4) ur, ROUND(AVG(hours_into_episode),1) h FROM decisions WHERE leverage>=20 AND p_liq_24h BETWEEN 0.25 AND 0.45 GROUP BY action, keep\"}")
```

## tool-return

```
{
 "columns": [
  "b",
  "n",
  "lost",
  "pnl",
  "iv",
  "h"
 ],
 "rows": [
  [
   "a25+",
   16,
   0.107,
   -0.061,
   5.44,
   49.6
  ],
  [
   "b10-25",
   13,
   0.158,
   0.007,
   3.31,
   150.99
  ],
  [
   "c5-10",
   11,
   0.124,
   -0.101,
   0.82,
   61.88
  ],
  [
   "d<5",
   78,
   0.012,
   -0.001,
   0.04,
   29.15
  ]
 ]
}
```

## tool-return

```
{
 "columns": [
  "action",
  "keep",
  "n",
  "liq",
  "ur",
  "h"
 ],
 "rows": [
  [
   "reduce",
   0.3,
   1,
   0.0,
   -0.0006,
   37.8
  ],
  [
   "reduce",
   0.4,
   2,
   0.0,
   0.0017,
   39.0
  ],
  [
   "reduce",
   0.5,
   1,
   0.0,
   0.0026,
   1.0
  ]
 ]
}
```

## tool-call

```
memory_sql("{\"sql\": \"SELECT action, keep, COUNT(*) n, ROUND(AVG(liquidated_after),3) liq, ROUND(AVG(p_liq_24h),2) p, ROUND(AVG(hours_into_episode),1) h FROM decisions WHERE leverage>=20 AND FORCED_close=0 GROUP BY action, keep\"}")
```

## tool-return

```
{
 "error": "no such column: FORCED_close"
}
```

## tool-call

```
memory_sql("{\"sql\": \"SELECT action, keep, COUNT(*) n, ROUND(AVG(liquidated_after),3) liq, ROUND(AVG(p_liq_24h),2) p, ROUND(AVG(hours_into_episode),1) h FROM decisions WHERE leverage>=20 GROUP BY action, keep ORDER BY n DESC LIMIT 12\"}")
```

## tool-return

```
{
 "columns": [
  "action",
  "keep",
  "n",
  "liq",
  "p",
  "h"
 ],
 "rows": [
  [
   "reduce",
   0.1,
   14,
   0.0,
   0.85,
   31.1
  ],
  [
   "reduce",
   0.3,
   10,
   0.0,
   0.53,
   12.3
  ],
  [
   "close",
   0.0,
   7,
   0.0,
   0.9,
   28.9
  ],
  [
   "reduce",
   0.2,
   6,
   0.0,
   0.67,
   11.8
  ],
  [
   "reduce",
   0.8,
   6,
   0.0,
   0.11,
   76.5
  ],
  [
   "continue",
   1.0,
   5,
   0.0,
   0.03,
   123.8
  ],
  [
   "reduce",
   0.4,
   2,
   0.0,
   0.39,
   39.0
  ],
  [
   "reduce",
   0.7,
   2,
   0.0,
   0.16,
   71.4
  ],
  [
   "reduce",
   0.9,
   2,
   0.0,
   0.08,
   1.0
  ],
  [
   "reduce",
   0.5,
   1,
   0.0,
   0.27,
   1.0
  ]
 ]
}
```

## tool-call

```
final_result("{\"decisions\": [{\"leg\": \"L4\", \"action\": \"reduce\", \"reason\": \"25x BTC long with only 0.98 daily-sigma to liquidation, p_liq_24h 0.33 and collateral_left_share already 1.09, while BTC volatility is 2.17x its 7-day median; memory shows high-leverage reviews at this p_liq band (0.25-0.45, including a matching 0.5 keep) were cut with zero later liquidations, so cut to the admissible_keep 0.5 rather than close a position that is still modestly in profit.\"}]}")
```

## tool-return

```
Final result processed.
```

## applied

```
[
 {
  "leg": "L4",
  "keep": 0.5,
  "deterministic_keep": 0.5,
  "p": 0.3268688393606838,
  "action": "reduce",
  "reason": "25x BTC long with only 0.98 daily-sigma to liquidation, p_liq_24h 0.33 and collateral_left_share already 1.09, while BTC volatility is 2.17x its 7-day median; memory shows high-leverage reviews at this p_liq band (0.25-0.45, including a matching 0.5 keep) were cut with zero later liquidations, so cut to the admissible_keep 0.5 rather than close a position that is still modestly in profit."
 }
]
```