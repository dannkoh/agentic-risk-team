# Monitoring agent, memory = reflected

status ok, usage {"input_tokens": 13750, "cache_write_tokens": 0, "cache_write_1h_tokens": 0, "cache_read_tokens": 10880, "output_tokens": 598, "unmeasured_requests": 0, "output_reasoning_tokens": 0, "input_audio_tokens": 0, "cache_audio_read_tokens": 0, "output_audio_tokens": 0, "audio_seconds": 0, "details": {"prompt_cache_hit_tokens": 10880, "prompt_cache_miss_tokens": 2870}, "cost": "0.000821940", "requests": 6, "tool_calls": 8}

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
  "L1": {
   "asset": "BTC",
   "side": "long",
   "size_usd": 100299.61,
   "collateral_usd": 20016.18,
   "remaining_usd": 20072.62,
   "collateral_left_share": 1.0006,
   "leverage": 5.01,
   "unrealised_return": 0.0013,
   "dist_to_liquidation": 0.1949,
   "dist_sigma": 19.184,
   "p_liq_24h": 0.0,
   "admissible_keep": 1.0,
   "hours_held": 8.0,
   "trims_so_far": 0,
   "allowed_actions": [
    "continue",
    "close"
   ],
   "forced_close": false
  }
 },
 "account": {
  "open_positions": 1,
  "collateral_usd": 20016.18,
  "size_usd": 100299.61,
  "hours_in_episode": 8.0
 },
 "gamma": 0.05,
 "exit_threshold": 0.5,
 "latest_order": {
  "notional_usd": 100299.61,
  "collateral_usd": 20130.38,
  "adds_to_held_position": false,
  "minutes_ago": 480
 }
}
```

## tool-call

```
market("{\"asset\": \"BTC\", \"window_minutes\": 60}")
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
 "return_": -0.002,
 "high_low_range": 0.0035,
 "realised_vol_day": 0.0107,
 "ewma_vol_day": 0.0102,
 "vol_vs_7day_median": 0.5618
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
  "episodes": 138,
  "decisions": 29331,
  "notes": 4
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
memory_sql("{\"sql\": \"SELECT action, ROUND(keep,2) k, COUNT(*) n, ROUND(AVG(liquidated_after),3) liq, ROUND(AVG(dist_sigma),1) ds FROM decisions WHERE dist_sigma > 12 GROUP BY action, k\"}")
```

## tool-call

```
memory_sql("{\"sql\": \"SELECT * FROM notes\"}")
```

## tool-return

```
{
 "columns": [
  "action",
  "k",
  "n",
  "liq",
  "ds"
 ],
 "rows": [
  [
   "continue",
   1.0,
   12033,
   0.0,
   32.1
  ]
 ]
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
   64.8,
   "extreme_leverage_reduced_then_held_into_drift",
   "Opened a single ETH long at ~99.7x leverage, where p_liq_24h was 0.90 and distance to liquidation only 0.12 daily sigma; the monitor's one intervention cut it to 0.1 (leverage 10.73, p_liq 0.007) and the position was never liquidated. The trader then held that residual 10.73x long for the remaining ~2.5 h through unrealised losses (to -0.0077), ending the episode at -0.196 of posted collateral, the worst loss_share among 77 recorded episodes (mean 0.035). Across memory, episodes reaching 99x+ average lost_share 0.162 and net -0.130 versus 0.008/+0.002 for episodes capped below 5x, so the damage traces to the initial sizing, not the holding. A future monitor should treat any leverage near 100x as a near-certain-liquidation setup rather than a borderline one, and afterwards watch for a trader who keeps a decelerated position open through a one-sided ETH move (-3.4% over the last day, realised vol 3.7%/day) instead of closing it."
  ],
  [
   "03f24c6c",
   101.4,
   "patient_low_leverage_hold_to_profit",
   "This episode (03f24c6c) ran about 103 hours with 2 legs and $11,217 posted, max leverage 1.58, no liquidations and no interventions, ending +7.0% net (lost_share 0.16%). Every one of the 1,031 monitor decisions in memory was 'continue' and none were followed by liquidation, with average distance-to-trigger ~19.8 sigma. Context: BTC was down 7.1% over the last 7 days with range 15.7% and daily vol ~3.5%, 1.35x its 7-day median, so the gain came in a falling, elevated-vol tape. Across 39 memory episodes the average net is -0.5% and only one other episode exceeded +5%, so this is an outlier, not a pattern. A future monitor should not treat the low leverage and small losses as blanket safety: keep tracking leverage and liquidation distance, since comparable low-leverage episodes are available only for this single trader."
  ],
  [
   "066976bd",
   107.6,
   "brief_two_leg_scalp_small_loss",
   "Episode 066976bd lasted only 0.07 h (about 4 minutes) and opened 2 legs on $63.54 of posted collateral, losing 1.09% of it (net_pnl_share -0.0109) with no liquidations and no monitor interventions. All 17 decision records in memory belong to other episodes, so this episode has zero review snapshots: leverage, distance to liquidation and collateral-left are unknown, which is why it cannot be described as either a de-risking or an add-to-losers case. This trader (c6aed4bf) has no earlier episode in memory, so there is no history to compare; the population average episode is also very short (0.095 h) with 1.11 legs and small losses (avg net -0.35% of collateral), and across all 19 episodes there are zero liquidations and zero interventions. Next time, a monitor should capture at least one review snapshot for very short, multi-leg episodes like this one so the risk path can be judged; with no snapshots, the only actionable fact is the small realised loss and the absence of any exchange liquidation."
  ],
  [
   "0a229f15",
   14.4,
   "high_leverage_cut_then_held_short_into_loss",
   "Trader 56c767a5 ran 3 ETH short legs over 2.22 h with $100.65 posted, max leverage 62.44x, ending at -0.493 of posted collateral with 1 liquidation and 2 monitor interventions. Both extreme-leverage entries were the problem: L1 at 62.44x (p_liq_24h 0.82, dist_sigma 0.23 sigma) and L2 at 49.97x (p_liq_24h 0.80) were each cut to keep=0.1 by the monitor, after which leverage fell to 7.57x and 6.61x with p_liq_24h of 0.0002-0.003. Every subsequent review was 'continue' even as unrealised returns on both legs drifted steadily worse (L1 to -0.035, L2 to -0.025) and collateral_left_share fell (L1 0.959 to 0.729), which is consistent with a short against an up-tape (ETH +0.83% over 180 min, realised vol 0.038/day, 1.68x its 7-day median). No decisions on the decelerated legs were followed by liquidation, but the episode still lost ~half the collateral. A future monitor should treat 50x+ leverage with p_liq_24h above 0.75 as a near-certain-loss sizing rather than borderline, and after the cut, flag a trader holding a residual short with monotonically worsening unrealised PnL in an elevated-vol uptrend instead of only checking liquidation distance."
  ]
 ]
}
```

## tool-call

```
memory_sql("{\"sql\": \"SELECT CASE WHEN leverage<5 THEN '<5' WHEN leverage<10 THEN '5-10' WHEN leverage<20 THEN '10-20' ELSE '20+' END b, COUNT(*) n, ROUND(AVG(liquidated_after),3) liq, ROUND(AVG(lost_ep.ep),3) FROM decisions d JOIN (SELECT episode_id, lost_share*1.0 ep FROM episodes) lost_ep USING(episode_id) GROUP BY b\"}")
```

## tool-call

```
market("{\"asset\": \"BTC\", \"window_minutes\": 1440}")
```

## tool-return

```
{
 "columns": [
  "b",
  "n",
  "liq",
  "ROUND(AVG(lost_ep.ep),3)"
 ],
 "rows": [
  [
   "10-20",
   4908,
   0.0,
   0.293
  ],
  [
   "20+",
   83,
   0.0,
   0.117
  ],
  [
   "5-10",
   8536,
   0.0,
   0.177
  ],
  [
   "<5",
   15804,
   0.0,
   0.124
  ]
 ]
}
```

## tool-return

```
{
 "asset": "BTC",
 "window_minutes": 1440,
 "return_": -0.0018,
 "high_low_range": 0.01,
 "realised_vol_day": 0.0087,
 "ewma_vol_day": 0.0102,
 "vol_vs_7day_median": 0.5618
}
```

## tool-call

```
memory_sql("{\"sql\": \"SELECT action, COUNT(*) n, ROUND(AVG(liquidated_after),4) liq FROM decisions GROUP BY action\"}")
```

## tool-return

```
{
 "columns": [
  "action",
  "n",
  "liq"
 ],
 "rows": [
  [
   "close",
   7,
   0.0
  ],
  [
   "continue",
   29158,
   0.0
  ],
  [
   "reduce",
   166,
   0.0
  ]
 ]
}
```

## tool-call

```
final_result("{\"decisions\": [{\"leg\": \"L1\", \"action\": \"continue\", \"reason\": \"Held BTC long at 5.0x has 19.2 daily-sigma distance to liquidation, p_liq_24h 0.0, collateral intact (1.0006) with tiny +0.13% unrealised, and quiet low-vol BTC (vol 0.56x its 7-day median, -0.2% over 24h); memory shows every comparable decision at dist_sigma >12 (12,033 cases) was 'continue' with zero liquidations, and reduce is not allowed anyway.\"}]}")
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
  "p": 5.017499317074162e-82,
  "action": "continue",
  "reason": "Held BTC long at 5.0x has 19.2 daily-sigma distance to liquidation, p_liq_24h 0.0, collateral intact (1.0006) with tiny +0.13% unrealised, and quiet low-vol BTC (vol 0.56x its 7-day median, -0.2% over 24h); memory shows every comparable decision at dist_sigma >12 (12,033 cases) was 'continue' with zero liquidations, and reduce is not allowed anyway."
 }
]
```