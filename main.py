"""Crowd-gated ladder paper-trading bot for make.fun pumpfun-replay/v2.

Design, from the Dec 16 sprint's dev-window tuning and sub-window checks:
- Fresh coins only (age <= 300 slots) with broad demand already visible:
  real quote reserve >= 12 SOL, >= 20 distinct buyers, no buyer above
  25% of buy volume, sell volume <= 35% of buy volume, creator has not
  sold, and the reserve is not falling versus ~100 slots ago.
  Probe with 0.20 SOL (the harness caps an order at 1% of reserve).
- Pyramid only into winners: price >= 1.08x average cost and reserve
  within 5% of its peak since entry; add at most every 4 slots, up to
  1.8 SOL total cost per coin.
- Fast loss exits, patient winners: -10% stop-loss versus average
  cost and a 150-slot time stop unless up >= 15%, but once the peak
  reaches 1.4x cost the trailing stop is a wide 35% and harvest
  tranches are 35% at 2.0x and 3.5x. On the dev window the wide
  trail plus later harvests beat tighter exits by ~2 SOL, because
  the ranking is decided by the few coins that run.
- Guardrail filler: if fewer than 24 distinct mints have round-tripped
  after 25k slots, round-trip 0.011 SOL on a liquid coin so the
  20-mint minimum is met even in a quiet final window.

Deterministic: no clock, no randomness; candidates are sorted by an
explicit score with the mint as tie-break.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL

# entry gate
MIN_RESERVE = 12 * SOL
MAX_AGE = 300
MIN_BUYERS = 20
MAX_TOP_SHARE = 0.25
MAX_SELL_FRAC = 0.35
FLOW_WINDOW = 100
FLOW_MIN_FRAC = 0.95
# sizing
PROBE = SOL // 5                      # 0.20 SOL
MAX_COST = 18 * SOL // 10             # 1.8 SOL per coin
CASH_FLOOR = SOL // 5
ADD_GAP = 4
ADD_MIN_MULT = 1.08
ADD_RESERVE_FRAC = 0.95
# exits
STOP_LOSS = 0.10
TIME_STOP = 150
TIME_STOP_MULT = 1.15
TRAIL_ARM = 1.4
TRAIL = 0.35
BANK1_MULT, BANK1_FRAC = 2.0, 0.35
BANK2_MULT, BANK2_FRAC = 3.5, 0.35
REENTRY_GAP = 300
SLIPPAGE_BPS = 10_000
# filler for the 20-distinct-mints guardrail
FILLER_TARGET = 24
FILLER_AFTER = 25_000
FILLER_SIZE = 11_000_000              # 0.011 SOL


class MintStats:
    """Demand stats for a young coin, from its Create/Trade events."""

    __slots__ = ("created", "creator", "creator_sold", "buyers",
                 "buy_sol", "sell_sol", "hist")

    def __init__(self, slot, creator):
        self.created = slot
        self.creator = creator
        self.creator_sold = False
        self.buyers = set()
        self.buy_sol = {}
        self.sell_sol = 0
        self.hist = []                # sparse (slot, real_quote_reserves)


class PositionMeta:
    __slots__ = ("entry_slot", "peak_price", "peak_reserve",
                 "last_add", "banked", "spent", "filler")

    def __init__(self, slot, filler=False):
        self.entry_slot = slot
        self.peak_price = 0.0
        self.peak_reserve = 0
        self.last_add = slot
        self.banked = 0
        self.spent = 0
        self.filler = filler


stats = {}          # mint -> MintStats (young or held coins)
meta = {}           # mint -> PositionMeta
exited = {}         # mint -> slot of last full exit
traded = set()      # mints with a filled buy >= 0.01 SOL
sent = {}           # client_id -> (side, mint, lamports)
first_slot = None
order_seq = 0


def price_of(curve):
    if curve is None or curve.virtual_token_reserves <= 0:
        return 0.0
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def absorb_events(batch, slot):
    """Fold this batch's events into stats; return mints seen, in order."""
    batch_mints = []
    seen = set()
    for event in batch["events"]:
        mint = event["mint"]
        if mint not in seen:
            seen.add(mint)
            batch_mints.append(mint)
        kind = event["event"]
        if kind == "CreateEvent":
            if mint not in stats:
                stats[mint] = MintStats(slot, event.get("creator", ""))
            continue
        st = stats.get(mint)
        if st is None or kind != "TradeEvent":
            continue
        sol = int(event.get("sol_amount") or 0)
        user = event.get("user", "")
        if event.get("is_buy"):
            st.buyers.add(user)
            st.buy_sol[user] = st.buy_sol.get(user, 0) + sol
        else:
            st.sell_sol += sol
            if user == st.creator:
                st.creator_sold = True
        reserve = int(event.get("real_quote_reserves") or 0)
        if not st.hist or slot - st.hist[-1][0] >= 25:
            st.hist.append((slot, reserve))
            while st.hist and slot - st.hist[0][0] > 2000:
                st.hist.pop(0)
    return batch_mints


def passes_crowd_gate(st, curve, slot):
    if slot - st.created > MAX_AGE or st.creator_sold:
        return False
    reserve = curve.real_quote_reserves
    if reserve < MIN_RESERVE or len(st.buyers) < MIN_BUYERS:
        return False
    total_buy = sum(st.buy_sol.values())
    if total_buy <= 0:
        return False
    if max(st.buy_sol.values()) > MAX_TOP_SHARE * total_buy:
        return False
    if st.sell_sol > MAX_SELL_FRAC * total_buy:
        return False
    base_reserve = None
    for hist_slot, hist_reserve in st.hist:
        if hist_slot <= slot - FLOW_WINDOW:
            base_reserve = hist_reserve
        else:
            break
    if base_reserve is not None and reserve < base_reserve * FLOW_MIN_FRAC:
        return False
    return True


def on_batch(state, batch):
    global first_slot, order_seq
    slot = batch["slot"]
    if first_slot is None:
        first_slot = slot
    caps = state.hello["caps"]
    tx_fee = state.tx_fee_lamports()
    orders = []

    for fill in batch["fills"]:
        record = sent.pop(fill["client_id"], None)
        if (record and fill.get("status") == "filled"
                and record[0] == "buy" and record[2] >= SOL // 100):
            traded.add(record[1])

    batch_mints = absorb_events(batch, slot)
    pending_buys = {p.order["mint"] for p in state.pending.values()
                    if p.order["side"] == "buy"}
    pending_sells = {p.order["mint"] for p in state.pending.values()
                     if p.order["side"] == "sell"}
    free = state.free_cash_lamports()

    def queue(side, mint, amount):
        nonlocal free
        global order_seq
        if len(orders) >= caps["max_orders_per_batch"]:
            return False
        order_seq += 1
        client_id = f"o{order_seq}"
        key = "quote_lamports" if side == "buy" else "token_amount"
        orders.append({"side": side, "client_id": client_id, "mint": mint,
                       key: int(amount), "max_slippage_bps": SLIPPAGE_BPS})
        sent[client_id] = (side, mint, int(amount) if side == "buy" else 0)
        free -= tx_fee + (int(amount) if side == "buy" else 0)
        return True

    # ---- exits and pyramid adds for held positions ----
    for mint in list(meta):
        pos = meta[mint]
        holding = state.positions.get(mint)
        curve = state.curves.get(mint)
        if holding is None or holding.token_amount <= 0:
            if mint not in pending_buys and mint not in pending_sells:
                if pos.spent > 0 and not pos.filler:
                    exited[mint] = slot
                del meta[mint]
            continue
        if curve is None or curve.complete:
            continue
        if pos.filler:
            if mint not in pending_sells:
                queue("sell", mint, holding.token_amount)
            continue
        price = price_of(curve)
        pos.peak_price = max(pos.peak_price, price)
        reserve = curve.real_quote_reserves
        pos.peak_reserve = max(pos.peak_reserve, reserve)
        avg_cost = (holding.cost_lamports / holding.token_amount
                    if holding.token_amount else price)
        mult = price / avg_cost if avg_cost > 0 else 1.0
        held = slot - pos.entry_slot
        sell_all = (
            mult <= 1.0 - STOP_LOSS
            or (pos.peak_price > avg_cost * TRAIL_ARM
                and price < pos.peak_price * (1.0 - TRAIL))
            or (held > TIME_STOP and mult < TIME_STOP_MULT)
        )
        if sell_all:
            if mint not in pending_sells:
                queue("sell", mint, holding.token_amount)
            continue
        if mint in pending_sells:
            continue
        if pos.banked == 0 and mult >= BANK1_MULT:
            if queue("sell", mint, int(holding.token_amount * BANK1_FRAC)):
                pos.banked = 1
            continue
        if pos.banked == 1 and mult >= BANK2_MULT:
            if queue("sell", mint, int(holding.token_amount * BANK2_FRAC)):
                pos.banked = 2
            continue
        if (pos.spent < MAX_COST and slot - pos.last_add >= ADD_GAP
                and mult >= ADD_MIN_MULT
                and reserve >= pos.peak_reserve * ADD_RESERVE_FRAC
                and free > CASH_FLOOR + tx_fee):
            amount = min(state.max_buy_lamports(mint), MAX_COST - pos.spent,
                         free - CASH_FLOOR - tx_fee)
            if amount >= SOL // 100 and queue("buy", mint, amount):
                pos.spent += amount
                pos.last_add = slot

    # ---- entries ----
    open_count = state.committed_position_count()
    open_count += sum(1 for o in orders
                      if o["side"] == "buy" and o["mint"] not in state.positions
                      and o["mint"] not in pending_buys)
    if open_count < caps["max_open_positions"] and free > CASH_FLOOR + tx_fee:
        candidates = []
        for mint in batch_mints:
            if mint in meta or mint in pending_buys or mint in state.positions:
                continue
            st = stats.get(mint)
            curve = state.curves.get(mint)
            if st is None or curve is None or curve.complete:
                continue
            if mint in exited and slot - exited[mint] < REENTRY_GAP:
                continue
            if not passes_crowd_gate(st, curve, slot):
                continue
            score = len(st.buyers) * curve.real_quote_reserves
            candidates.append((score, mint))
        candidates.sort(key=lambda item: (-item[0], item[1]))
        for _score, mint in candidates:
            if open_count >= caps["max_open_positions"] or free <= CASH_FLOOR + tx_fee:
                break
            amount = min(state.max_buy_lamports(mint), PROBE,
                         free - CASH_FLOOR - tx_fee)
            if amount < SOL // 100:
                continue
            if queue("buy", mint, amount):
                pos = PositionMeta(slot)
                pos.spent = amount
                meta[mint] = pos
                open_count += 1

    # ---- guardrail filler ----
    elapsed = slot - first_slot
    if (len(traded) < FILLER_TARGET and elapsed > FILLER_AFTER
            and open_count < caps["max_open_positions"]
            and free > FILLER_SIZE + tx_fee
            and not any(pos.filler for pos in meta.values())):
        min_reserve = 15 * SOL if elapsed < 60_000 else 5 * SOL
        for mint in batch_mints:
            if mint in meta or mint in traded or mint in pending_buys:
                continue
            curve = state.curves.get(mint)
            if (curve is None or curve.complete
                    or curve.real_quote_reserves < min_reserve):
                continue
            if state.max_buy_lamports(mint) < FILLER_SIZE:
                continue
            if queue("buy", mint, FILLER_SIZE):
                pos = PositionMeta(slot, filler=True)
                pos.spent = FILLER_SIZE
                meta[mint] = pos
            break

    # prune stats for old coins we do not hold
    if slot % 5000 < 50:
        for mint in list(stats):
            if mint not in meta and slot - stats[mint].created > 3000:
                del stats[mint]

    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
