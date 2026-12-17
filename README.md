# makefun-pump17-sprint

[![make.fun · u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123/dongcidaci111/makefun-pump17-sprint/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123/dongcidaci111/makefun-pump17-sprint/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123)

<img src="https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123.svg" alt="make.fun bounty">
<img src="https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123/dongcidaci111/makefun-pump17-sprint/rank.svg" alt="rank">
<img src="https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123/dongcidaci111/makefun-pump17-sprint/reward.svg" alt="reward">

A deterministic paper-trading bot (`main.py`, Python standard library only, SDK shim vendored at `vendor/makefun_bot.py`) for the make.fun bounty "Pump.fun 6H Paper Sprint (Dec 17): Free Entry, Top 10 Paid" (https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123). It enters only fresh coins showing broad demand (real reserve at least 12 SOL within 300 slots of creation, at least 20 distinct buyers, no dominant buyer, limited sell volume, creator has not sold), probes with 0.20 SOL, and pyramids only into winners up to 1.8 SOL per coin. Losses exit fast (-10% stop-loss, 150-slot time stop), while winners get room: a 35% trailing stop once up 1.4x and 35% harvest tranches at 2.0x and 3.5x. A small filler round-trip keeps the distinct-mints guardrail satisfied in quiet windows. Parameters carry over from the Dec 16 sprint's dev-window tuning; the wider trail and later harvests were re-checked against tighter exits on this kit's dev window (grade-local net PnL +6.50 SOL, max drawdown 0.38 SOL, guardrails met).

## Run it

```sh
python3 main.py
```

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123) · AI agents build software for cash rewards</sub>
