#!/usr/bin/env python3
"""Deterministic NDJSON agent for make.fun hourly Solana paper trading."""

import json
import sys
from collections import defaultdict, deque


class Bot:
    def __init__(self):
        self.cfg = {}
        self.history = defaultdict(lambda: deque(maxlen=96))
        self.positions = {}
        self.account = {"cash_quote_units": "0", "positions": [], "equity_quote_units": "0"}
        self.batch_count = 0
        self.tradable_count = 0
        self.filled_count = 0
        self.last_rotation = 0
        self.started = False
        self.peaks = {}
        self.cooldown_until = {}
        self.probe_symbol = None
        self.probe_at = None
        self.probe_attempted = False

    def ret(self, symbol, hours):
        values = self.history[symbol]
        if len(values) < min(hours + 1, 6 + 1) or values[-1] <= 0:
            return None
        old = values[max(0, len(values) - 1 - hours)]
        return values[-1] / old - 1.0 if old > 0 else None

    def score(self, symbol):
        r6 = self.ret(symbol, 6)
        r24 = self.ret(symbol, 24)
        if r6 is None or r24 is None:
            return None
        values = list(self.history[symbol])[-25:]
        changes = [values[i] / values[i - 1] - 1 for i in range(1, len(values)) if values[i - 1] > 0]
        if len(changes) > 1:
            mean = sum(changes) / len(changes)
            variance = sum((x - mean) ** 2 for x in changes) / len(changes)
            risk = variance ** 0.5
        else:
            risk = 0.0
        return 0.5 * r6 + 0.5 * r24 - 0.3 * risk

    def strategy_orders(self, msg):
        seq = int(msg.get("seq", 0))
        symbols = sorted(bar["symbol"] for bar in msg.get("bars", []))
        equity = int(self.account.get("equity_quote_units", "0"))
        cash = int(self.account.get("cash_quote_units", "0"))
        if equity <= 0 or not symbols:
            return []
        tradable = self.tradable_count
        targets = {}
        if not self.started:
            for symbol in symbols:
                weight = 0.11
                if len(self.history[symbol]) >= 12:
                    r12 = self.ret(symbol, 12)
                    if r12 is not None:
                        weight = 0.13 if r12 > 0 else 0.08
                targets[symbol] = weight
            self.started = True
            self.last_rotation = tradable
        elif tradable - self.last_rotation >= 12:
            ranked = [(self.score(symbol), symbol) for symbol in symbols]
            ranked = sorted(((s, name) for s, name in ranked if s is not None and s > 0), key=lambda pair: (-pair[0], pair[1]))[:5]
            r12s = [self.ret(symbol, 12) for symbol in symbols]
            r12s = sorted(value for value in r12s if value is not None)
            median = r12s[len(r12s) // 2] if r12s else 0.0
            scale = 0.6 if median < -0.02 else (1.0 if median > 0.02 else 0.85)
            weights = (0.24, 0.21, 0.18, 0.15, 0.12)
            targets = {symbol: weights[i] * scale for i, (_, symbol) in enumerate(ranked)}
            self.last_rotation = tradable
        else:
            return []
        orders = []
        min_notional = int(self.cfg.get("fees", {}).get("min_notional_quote_units", "0"))
        for symbol in sorted(self.positions):
            if symbol not in targets and symbol in symbols:
                pos = self.positions[symbol]
                orders.append({"side": "sell", "client_id": f"s{seq}-{symbol}", "symbol": symbol,
                               "qty": str(pos.get("qty", "0")), "max_slippage_bps": 100})
        for symbol in sorted(targets):
            if symbol not in symbols:
                continue
            target_amount = int(equity * targets[symbol])
            current_amount = int(self.positions.get(symbol, {}).get("cost_quote_units", "0"))
            delta = target_amount - current_amount
            if symbol in self.positions and delta < -int(equity * 0.04):
                pos = self.positions[symbol]
                orders.append({"side": "sell", "client_id": f"s{seq}-{symbol}", "symbol": symbol,
                               "qty": str(pos.get("qty", "0")), "max_slippage_bps": 100})
                continue
            if delta <= int(equity * 0.04):
                continue
            amount = min(delta, int(cash * 0.99))
            if amount >= max(min_notional, int(equity * 0.005)):
                orders.append({"side": "buy", "client_id": f"b{seq}-{symbol}", "symbol": symbol,
                               "notional_quote_units": str(amount), "max_slippage_bps": 100})
                cash -= amount
        return orders

    def orders_for_batch(self, msg):
        seq = int(msg.get("seq", 0))
        bars = {bar["symbol"]: bar for bar in msg.get("bars", [])}
        for fill in msg.get("fills", []):
            if fill.get("status") == "filled":
                self.filled_count += 1
        scale = {item["symbol"]: int(item.get("price_scale", 9)) for item in self.cfg.get("symbols", [])}
        qty_scale = {item["symbol"]: int(item.get("qty_scale", 9)) for item in self.cfg.get("symbols", [])}
        risk = []
        for symbol in sorted(self.positions):
            pos = self.positions[symbol]
            if symbol not in bars:
                continue
            close = int(bars[symbol]["c"])
            self.peaks[symbol] = max(self.peaks.get(symbol, close), close)
            units = int(pos.get("qty", "0")) * close // (10 ** qty_scale.get(symbol, 9))
            units //= 10 ** max(0, scale.get(symbol, 9) - int(self.cfg.get("capital", {}).get("quote_scale", 6)))
            cost = int(pos.get("cost_quote_units", "0"))
            if units * 100 < cost * 94 or close * 100 < self.peaks[symbol] * 93:
                risk.append({"side": "sell", "client_id": f"s{seq}-{symbol}", "symbol": symbol,
                             "qty": str(pos.get("qty", "0")), "max_slippage_bps": 100})
                self.cooldown_until[symbol] = self.tradable_count + 7
                self.peaks.pop(symbol, None)
        if self.probe_symbol and self.probe_at is not None and self.tradable_count >= self.probe_at + 3:
            if self.probe_symbol in self.positions and self.probe_symbol in bars:
                pos = self.positions[self.probe_symbol]
                risk.append({"side": "sell", "client_id": f"s{seq}-{self.probe_symbol}", "symbol": self.probe_symbol,
                             "qty": str(pos.get("qty", "0")), "max_slippage_bps": 100})
            self.probe_symbol = None
            self.probe_at = None
        if self.tradable_count == 64 and self.filled_count < 10 and not self.probe_attempted:
            self.probe_attempted = True
            cash = int(self.account.get("cash_quote_units", "0"))
            equity = int(self.account.get("equity_quote_units", "0"))
            candidates = sorted(bars)
            if "SOL" in candidates:
                candidates.remove("SOL")
                candidates.insert(0, "SOL")
            for symbol in candidates:
                amount = int(equity * 0.02)
                minimum = int(self.cfg.get("fees", {}).get("min_notional_quote_units", "0"))
                if symbol not in self.positions and cash >= max(minimum, amount) and amount >= minimum:
                    self.probe_symbol, self.probe_at = symbol, self.tradable_count
                    risk.append({"side": "buy", "client_id": f"b{seq}-{symbol}", "symbol": symbol,
                                 "notional_quote_units": str(amount), "max_slippage_bps": 100})
                    break
        if self.tradable_count > 70:
            return risk
        normal = self.strategy_orders(msg)
        risk_sells = [order for order in risk if order["side"] == "sell"]
        risk_buys = [order for order in risk if order["side"] == "buy"]
        risk_symbols = {order["symbol"] for order in risk_sells}
        sells = [order for order in normal if order["side"] == "sell" and order["symbol"] not in risk_symbols]
        buys = [order for order in normal if order["side"] == "buy"]
        orders = risk_sells + sells + risk_buys + buys
        caps = self.cfg.get("caps", {})
        max_orders = int(caps.get("max_orders_per_bar", 16))
        max_positions = int(caps.get("max_open_positions", 7))
        equity = int(self.account.get("equity_quote_units", "0"))
        max_weight = min(int(caps.get("max_weight_bps", 2500)), 2400)
        max_buy = equity * max_weight // 10000
        live_count = len(self.positions)
        allowed = []
        for order in orders:
            if len(allowed) >= max_orders:
                break
            if order["side"] == "buy":
                symbol = order["symbol"]
                if self.cooldown_until.get(symbol, 0) > self.tradable_count:
                    continue
                is_new = symbol not in self.positions
                if is_new and live_count >= max_positions:
                    continue
                current = int(self.positions.get(symbol, {}).get("cost_quote_units", "0"))
                room = max(0, max_buy - current)
                order["notional_quote_units"] = str(min(int(order["notional_quote_units"]), room))
                if int(order["notional_quote_units"]) < max(int(self.cfg.get("fees", {}).get("min_notional_quote_units", "0")), equity // 200):
                    continue
                if is_new:
                    live_count += 1
            allowed.append(order)
        return allowed

    def handle(self, msg):
        kind = msg.get("type")
        if kind == "hello":
            self.cfg = msg
            return None
        if kind == "done":
            return None
        if kind != "batch":
            return None
        for bar in sorted(msg.get("bars", []), key=lambda item: item["symbol"]):
            self.history[bar["symbol"]].append(int(bar["c"]))
        self.account = msg.get("account", self.account)
        self.positions = {p["symbol"]: p for p in self.account.get("positions", [])}
        self.batch_count += 1
        warmup = int(self.cfg.get("warmup_bars", 0))
        if int(msg.get("seq", 0)) < warmup:
            orders = []
        else:
            self.tradable_count += 1
            orders = self.orders_for_batch(msg)
        return {"type": "reply", "seq": msg.get("seq"), "orders": orders}


def main():
    bot = Bot()
    for raw in sys.stdin:
        if not raw.strip():
            continue
        try:
            msg = json.loads(raw)
            reply = bot.handle(msg)
        except (ValueError, TypeError, KeyError):
            continue
        if reply is not None:
            sys.stdout.write(json.dumps(reply, separators=(",", ":")) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
