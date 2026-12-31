"""Account-scoped paper orders and read-only Kite quote refreshes."""
from contextlib import closing
import datetime as dt
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
import os
import sqlite3
import threading
import time
from typing import Literal
import uuid

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator

import breakout_algo as algo
from trade_management import MANAGEMENT_RULE_VERSION, halfway_trigger, managed_bar

MARKET_TIMEZONE = dt.timezone(dt.timedelta(hours=5, minutes=30))

def paise(value):
    return int((Decimal(str(value)) * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))


def quote_time(value):
    if not value:
        return float('-inf')
    timestamp = dt.datetime.fromisoformat(value)
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=MARKET_TIMEZONE)
    return timestamp.timestamp()


def holding_days(order, as_of):
    """Calendar days in India from the actual fill, including overlapping trades."""
    if order['status'] not in {'open', 'closed'}:
        return None
    try:
        start = dt.datetime.fromisoformat(order['filled_at'])
        end = dt.datetime.fromisoformat(order['closed_at']) if order['status'] == 'closed' else as_of
        if start.tzinfo is None:
            start = start.replace(tzinfo=MARKET_TIMEZONE)
        if end.tzinfo is None:
            end = end.replace(tzinfo=MARKET_TIMEZONE)
        days = (end.astimezone(MARKET_TIMEZONE).date() - start.astimezone(MARKET_TIMEZONE).date()).days
        return days if days >= 0 else None
    except (KeyError, TypeError, ValueError):
        return None


class DemoBuy(BaseModel):
    model_config = ConfigDict(extra='forbid')
    symbol: str = Field(pattern=r'^[A-Z0-9&._-]{1,32}$')
    quantity: int = Field(ge=1, le=1_000_000, strict=True)
    order_type: Literal['market', 'limit'] = 'market'
    limit_price: float | None = Field(default=None, gt=0, le=10_000_000, allow_inf_nan=False)
    target_price: float = Field(gt=0, le=10_000_000, allow_inf_nan=False)
    stop_loss: float = Field(gt=0, le=10_000_000, allow_inf_nan=False)
    breakeven_at_half_target: bool = Field(default=True, strict=True)
    target_shift_after_first_target: bool = Field(default=True, strict=True)
    client_order_id: uuid.UUID

    @model_validator(mode='after')
    def validate_limit(self):
        if self.order_type == 'limit' and self.limit_price is None:
            raise ValueError('A limit price is required.')
        if self.order_type == 'market' and self.limit_price is not None:
            raise ValueError('Market orders do not have a limit price.')
        if paise(self.stop_loss) <= 0 or paise(self.target_price) <= paise(self.stop_loss):
            raise ValueError('Target must be above the stop loss.')
        return self


class DemoPortfolio:
    def __init__(self, path, terminal):
        self.path, self.terminal = path, terminal
        self.refresh_lock = threading.Lock()
        self.last_refresh_attempt = 0.0

    def transaction(self, owner, change=None):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.path.parent, 0o700)
        with closing(sqlite3.connect(self.path, timeout=15)) as db, db:
            os.chmod(self.path, 0o600)
            db.execute('CREATE TABLE IF NOT EXISTS demo_accounts (owner TEXT PRIMARY KEY, state TEXT NOT NULL)')
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT state FROM demo_accounts WHERE owner=?', (owner,)).fetchone()
            state = json.loads(row[0]) if row else {'orders': []}
            state.pop('cash_paise', None)  # Preserve existing orders when removing the old funding ledger.
            for order in state['orders']:
                if order['status'] == 'open' and order.get('management_rule_version') != MANAGEMENT_RULE_VERSION:
                    order.update(effective_stop_loss=order['entry_price'] if order.get('breakeven_activated') else order['stop_loss'],
                        original_target_stop_activated=False,
                        original_target_exit_activated=bool(order.get('target_shift_activated')),
                        management_rule_version=MANAGEMENT_RULE_VERSION)
            if change:
                change(state)
            observed = dt.datetime.now(dt.timezone.utc)
            snapshot = self.public(state, as_of=observed)
            if snapshot['total_return_pct'] is not None:
                point = {'date': observed.astimezone(MARKET_TIMEZONE).date().isoformat(),
                         'return_pct': snapshot['total_return_pct'], 'entry_value': snapshot['total_entry_value']}
                history = state.setdefault('return_history', [])
                if not history or point['date'] > history[-1]['date']:
                    history.append({**point, 'observed_at': observed.isoformat()})
                elif point['date'] == history[-1]['date'] and any(history[-1].get(key) != value for key, value in point.items()):
                    history[-1] = {**point, 'observed_at': observed.isoformat()}
                snapshot['return_history'] = [dict(point) for point in history]
            db.execute('INSERT INTO demo_accounts VALUES (?, ?) ON CONFLICT(owner) DO UPDATE SET state=excluded.state',
                       (owner, json.dumps(state, allow_nan=False)))
            return snapshot

    @staticmethod
    def public(state, *, as_of=None):
        as_of = as_of or dt.datetime.now(dt.timezone.utc)
        orders = [{**{key: value for key, value in order.items() if key != 'quote_key'},
                   'holding_days': holding_days(order, as_of)} for order in reversed(state['orders'])]
        durations = [order['holding_days'] for order in orders if order['status'] in {'open', 'closed'}]
        total_days = sum(durations) if all(days is not None for days in durations) else None
        positions = [order for order in state['orders'] if order['status'] == 'open']
        value = sum(paise(order['mark_price']) * order['quantity'] for order in positions)
        basis = sum(paise(order['entry_price']) * order['quantity'] for order in positions)
        closed = [order for order in state['orders'] if order['status'] == 'closed']
        realized = sum(paise(order['exit_price']) * order['quantity'] - paise(order['entry_price']) * order['quantity'] for order in closed)
        closed_basis = sum(paise(order['entry_price']) * order['quantity'] for order in closed)
        total_basis = basis + closed_basis
        return {'holdings_value': value / 100, 'invested_value': basis / 100,
                'prices_refreshed_at': state.get('prices_refreshed_at'),
                'unrealized_return_pct': (value - basis) / basis * 100 if basis else None,
                'realized_return_pct': realized / closed_basis * 100 if closed_basis else None,
                'total_entry_value': total_basis / 100,
                'total_return_pct': (value - basis + realized) / total_basis * 100 if total_basis else None,
                'return_history': [dict(point) for point in state.get('return_history', [])],
                'total_holding_days': total_days,
                'average_holding_days': total_days / len(durations) if total_days is not None and durations else None,
                'orders': orders}

    def stocks(self):
        return {stock['symbol']: stock for stock in self.terminal.snapshot().get('stocks', [])}

    @staticmethod
    def quote(stock):
        quote = stock.get('quote') or {}
        price = quote.get('last_price')
        if not isinstance(price, (float, int)) or not 0 < price < 10_000_000:
            raise HTTPException(409, 'No saved price is available for this stock. Refresh market data first.')
        return paise(price) / 100, quote.get('as_of'), f"{quote.get('as_of')}:{price}"

    @staticmethod
    def fill(state, order, price):
        if not order['stop_loss'] < price < order['target_price']:
            order.update(status='cancelled', reason='Saved price is outside the planned stop and target.')
            return
        extension = order.get('extension_target')
        if extension is None or extension <= order['target_price']:
            extension = round(price + 2 * (price - order['stop_loss']), 2)
        order.update(status='open', entry_price=price, filled_at=dt.datetime.now(dt.timezone.utc).isoformat(),
            mark_price=price, effective_stop_loss=order['stop_loss'], effective_target=order['target_price'],
            extension_target=extension if extension > order['target_price'] else None,
            breakeven_activated=False, target_shift_activated=False, original_target_stop_activated=False)

    def buy(self, owner, request):
        stock = self.stocks().get(request.symbol)
        if stock is None:
            raise HTTPException(422, 'Choose a stock from the available market universe.')
        def change(state):
            if any(order['client_order_id'] == str(request.client_order_id) for order in state['orders']):
                return
            price, as_of, quote_key = self.quote(stock)
            anchor = paise(request.limit_price) / 100 if request.order_type == 'limit' else price
            stop, target = paise(request.stop_loss) / 100, paise(request.target_price) / 100
            if not stop < anchor < target:
                raise HTTPException(422, 'Place stop loss below the buy price and target above it.')
            if len(state['orders']) >= 2000:
                raise HTTPException(409, 'This demo portfolio has reached its order limit.')
            order = {**request.model_dump(mode='json'), 'id': uuid.uuid4().hex, 'status': 'pending',
                'company_name': stock.get('company_name', ''), 'created_at': dt.datetime.now(dt.timezone.utc).isoformat(),
                'target_price': target, 'stop_loss': stop, 'limit_price': anchor if request.order_type == 'limit' else None,
                'quote_as_of': as_of, 'quote_key': quote_key,
                'extension_target': (stock.get('signal') or {}).get('extension_target'),
                'management_rule_version': MANAGEMENT_RULE_VERSION}
            if request.order_type == 'market' or price <= anchor:
                self.fill(state, order, price)
            state['orders'].append(order)
        return self.transaction(owner, change)

    @staticmethod
    def close(state, order, price, reason):
        order.update(status='closed', exit_price=price, exit_reason=reason,
            return_pct=(price - order['entry_price']) / order['entry_price'] * 100,
            closed_at=dt.datetime.now(dt.timezone.utc).isoformat())

    def refresh_live(self, owner):
        """Fetch only this account's active symbols. Never submit broker orders."""
        if not self.refresh_lock.acquire(blocking=False):
            raise HTTPException(429, 'Prices are being refreshed. Try again shortly.')
        try:
            snapshot = self.transaction(owner)
            symbols = {row['symbol'] for row in snapshot['orders'] if row['status'] in {'open', 'pending'}}
            if not symbols:
                return snapshot
            if time.monotonic() - self.last_refresh_attempt < 1.05:
                raise HTTPException(429, 'Please wait a moment before refreshing prices again.')
            self.last_refresh_attempt = time.monotonic()
            try:
                session = self.terminal.auth.store.load()
                if session is None or session.expires_at <= dt.datetime.now(dt.timezone.utc):
                    raise HTTPException(503, 'The administrator needs to reconnect Kite. Your saved prices are unchanged.')
                sdk = self.terminal.auth.client_factory(api_key=session.api_key, timeout=10)
                sdk.set_access_token(session.access_token)
                run, _ = self.terminal.latest_run()
                mapping = {row['symbol']: row.get('kite_symbol') or row['symbol']
                           for row in self.terminal.workspace_mapping(run)}
                keys = {symbol: f'NSE:{mapping.get(symbol, symbol)}' for symbol in sorted(symbols)}
                quotes = {}
                instruments = list(dict.fromkeys(keys.values()))
                for offset in range(0, len(instruments), 500):
                    if offset:
                        time.sleep(1.05)
                    quotes.update(sdk.quote(instruments[offset:offset + 500]))
                stocks = {}
                for symbol, key in keys.items():
                    quote = quotes.get(key) or {}
                    price = quote.get('last_price')
                    # Validate every quote before committing any account changes.
                    self.quote({'quote': {'last_price': price}})
                    timestamp = quote.get('last_trade_time') or quote.get('timestamp')
                    if isinstance(timestamp, str):
                        timestamp = dt.datetime.fromisoformat(timestamp)
                    if not isinstance(timestamp, dt.datetime):
                        raise ValueError('Missing quote timestamp')
                    if timestamp.tzinfo is None:
                        timestamp = timestamp.replace(tzinfo=MARKET_TIMEZONE)
                    stocks[symbol] = {'quote': {'last_price': price, 'as_of': timestamp.isoformat()}}
            except Exception:
                # Broker exceptions may contain credentials. Do not expose their text.
                raise HTTPException(503, 'Live prices are unavailable. Your saved prices are unchanged. Retry or ask the administrator to reconnect Kite.') from None
            return self.sync(owner, stocks=stocks, refreshed_at=dt.datetime.now(dt.timezone.utc).isoformat())
        finally:
            self.refresh_lock.release()

    def sync(self, owner, stocks=None, refreshed_at=None):
        stocks = self.stocks() if stocks is None else stocks
        def change(state):
            if refreshed_at:
                state['prices_refreshed_at'] = refreshed_at
            for order in state['orders']:
                if order['status'] not in {'open', 'pending'} or order['symbol'] not in stocks:
                    continue
                try:
                    price, as_of, key = self.quote(stocks[order['symbol']])
                except HTTPException:
                    continue
                previous_at = order.get('quote_as_of')
                older = quote_time(as_of) < quote_time(previous_at)
                if key == order['quote_key'] or older:
                    continue
                order.update(quote_key=key, quote_as_of=as_of)
                if order['status'] == 'pending':
                    if price <= order['limit_price']:
                        self.fill(state, order, price)
                    continue  # No exits using a price observation from before entry.
                order['mark_price'] = price
                outcome = managed_bar(algo.Candle(dt.date.today(), price, price, price, price, 1),
                    order['entry_price'], order['stop_loss'], order['target_price'],
                    halfway_trigger(order['entry_price'], order['target_price'], .01) if order['breakeven_at_half_target'] else None,
                    armed=order['breakeven_activated'],
                    extension_target=order['extension_target'] if order['target_shift_after_first_target'] else None,
                    target_shift_armed=order['target_shift_activated'],
                    original_target_reached=order.get('original_target_exit_activated', False))
                order.update(effective_stop_loss=outcome['effective_stop_loss'], effective_target=outcome['effective_target'],
                    target_shift_trigger_price=outcome['target_shift_trigger_price'],
                    breakeven_activated=outcome['breakeven_activated'], target_shift_activated=outcome['target_shift_activated'],
                    original_target_stop_activated=outcome['original_target_stop_activated'],
                    original_target_exit_activated=outcome['original_target_exit_activated'], management_rule_version=MANAGEMENT_RULE_VERSION)
                if outcome['exit_price'] is not None:
                    self.close(state, order, outcome['exit_price'], outcome['exit_reason'])
        return self.transaction(owner, change)

    def action(self, owner, identifier, action):
        stocks = self.stocks() if action == 'close' else {}
        def change(state):
            order = next((row for row in state['orders'] if row['id'] == identifier), None)
            if order is None:
                raise HTTPException(404, 'Demo order not found.')
            if action == 'cancel' and order['status'] == 'pending':
                order.update(status='cancelled', reason='Cancelled by you.')
            elif action == 'close' and order['status'] == 'open':
                stock = stocks.get(order['symbol'])
                if not stock:
                    raise HTTPException(409, 'Refresh saved market prices before closing this position.')
                price, as_of, key = self.quote(stock)
                if quote_time(as_of) < quote_time(order.get('quote_as_of')):
                    price = order['mark_price']
                self.close(state, order, price, 'manual_close')
            elif order['status'] not in {'closed', 'cancelled'}:
                raise HTTPException(409, 'This action is unavailable for the current order status.')
        return self.transaction(owner, change)


def install_demo_portfolio(app):
    service = DemoPortfolio(app.state.auth.store.path.parent / '.myalgo_demo/portfolio.sqlite3', app.state.terminal)
    app.state.demo_portfolio = service
    router = APIRouter(prefix='/api/demo-portfolio')
    def owner(request):
        identity = getattr(request.state, 'account_identity', None)
        if not identity:
            raise HTTPException(401, 'Sign in to use your demo portfolio.')
        if identity.get('role') == 'user' and not identity.get('id'):
            raise HTTPException(401, 'Your account could not be verified. Sign in again.')
        key = f"{identity.get('role')}:{identity.get('id')}"
        return hashlib.sha256(key.encode()).hexdigest()
    @router.get('')
    def snapshot(request: Request):
        return service.transaction(owner(request))
    @router.post('/orders')
    def buy(value: DemoBuy, request: Request):
        return service.buy(owner(request), value)
    @router.post('/sync')
    def sync(request: Request):
        return service.sync(owner(request))
    @router.post('/refresh')
    def refresh(request: Request):
        account = owner(request)
        if not app.state.terminal_access.status()['available']:
            raise HTTPException(503, 'Live prices are unavailable until the administrator reconnects Kite. Your saved prices are unchanged.')
        return service.refresh_live(account)
    @router.post('/orders/{identifier}/cancel')
    def cancel(identifier: str, request: Request):
        return service.action(owner(request), identifier, 'cancel')
    @router.post('/positions/{identifier}/close')
    def close(identifier: str, request: Request):
        return service.action(owner(request), identifier, 'close')
    app.include_router(router)
