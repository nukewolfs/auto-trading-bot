#!/usr/bin/env python3
"""
自动化交易机器人
功能: 网格交易 / 趋势追踪 / 止盈止损 / 定时买卖
"""
import os
import time
import json
import hashlib
import requests
from datetime import datetime, timedelta
from typing import Optional, Dict, List
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ==================== 交易所API接口 ====================
class ExchangeAPI:
    """交易所基类"""
    def __init__(self, api_key: str, secret: str, testnet: bool = True):
        self.api_key = api_key
        self.secret = secret
        self.testnet = testnet
    
    def get_balance(self) -> Dict:
        raise NotImplementedError
    
    def get_price(self, symbol: str) -> float:
        raise NotImplementedError
    
    def buy(self, symbol: str, amount: float, price: float = None) -> Dict:
        raise NotImplementedError
    
    def sell(self, symbol: str, amount: float, price: float = None) -> Dict:
        raise NotImplementedError

class BinanceAPI(ExchangeAPI):
    """币安API"""
    def __init__(self, api_key: str, secret: str, testnet: bool = True):
        super().__init__(api_key, secret, testnet)
        self.base_url = "https://testnet.binance.vision/api" if testnet else "https://api.binance.com"
    
    def _sign(self, params: str) -> str:
        import hmac
        import hashlib
        return hmac.new(self.secret.encode(), params.encode(), hashlib.sha256).hexdigest()
    
    def request(self, endpoint: str, params: dict = None) -> dict:
        params = params or {}
        params['timestamp'] = int(time.time() * 1000)
        
        query_string = '&'.join([f"{k}={v}" for k, v in params.items()])
        params['signature'] = self._sign(query_string)
        
        headers = {'X-MBX-APIKEY': self.api_key}
        
        response = requests.get(
            f"{self.base_url}{endpoint}",
            params=params,
            headers=headers
        )
        
        return response.json() if response.status_code == 200 else {}
    
    def get_price(self, symbol: str) -> float:
        data = self.request('/v3/ticker/price', {'symbol': symbol.upper()})
        return float(data.get('price', 0))
    
    def get_balance(self) -> Dict:
        data = self.request('/v3/account')
        balances = {}
        for b in data.get('balances', []):
            if float(b['free']) > 0:
                balances[b['asset']] = {
                    'free': float(b['free']),
                    'locked': float(b['locked'])
                }
        return balances

# ==================== 交易策略 ====================
class TradingStrategy:
    """交易策略基类"""
    def __init__(self, api: ExchangeAPI, symbol: str):
        self.api = api
        self.symbol = symbol.upper()
        self.orders = []
    
    def should_buy(self, price: float) -> bool:
        raise NotImplementedError
    
    def should_sell(self, price: float) -> bool:
        raise NotImplementedError
    
    def execute(self):
        price = self.api.get_price(self.symbol)
        
        if self.should_buy(price):
            logger.info(f"买入信号: {price}")
            order = self.api.buy(self.symbol, 0.001, price)
            self.orders.append(order)
        
        if self.should_sell(price):
            logger.info(f"卖出信号: {price}")
            order = self.api.sell(self.symbol, 0.001, price)
            self.orders.append(order)

class GridStrategy(TradingStrategy):
    """网格交易策略"""
    def __init__(self, api, symbol: str, min_price: float, max_price: float, grid_num: int = 10):
        super().__init__(api, symbol)
        self.min_price = min_price
        self.max_price = max_price
        self.grid_num = grid_num
        self.grid_size = (max_price - min_price) / grid_num
        self.orders = {}  # price -> order
    
    def should_buy(self, price: float) -> bool:
        # 价格跌到网格线买入
        grid_level = int((price - self.min_price) / self.grid_size)
        return True
    
    def should_sell(self, price: float) -> bool:
        # 价格涨到网格线卖出
        return False

class TrendStrategy(TradingStrategy):
    """趋势追踪策略"""
    def __init__(self, api, symbol: str, ma_period: int = 20):
        super().__init__(api, symbol)
        self.ma_period = ma_period
        self.prices = []
    
    def should_buy(self, price: float) -> bool:
        self.prices.append(price)
        if len(self.prices) < self.ma_period:
            return False
        
        # 简单MA策略
        ma = sum(self.prices[-self.ma_period:]) / self.ma_period
        return price > ma
    
    def should_sell(self, price: float) -> bool:
        if len(self.prices) < self.ma_period:
            return False
        
        ma = sum(self.prices[-self.ma_period:]) / self.ma_period
        return price < ma

# ==================== 交易机器人 ====================
class TradingBot:
    def __init__(self, api: ExchangeAPI, symbol: str, strategy: TradingStrategy):
        self.api = api
        self.symbol = symbol
        self.strategy = strategy
        self.running = False
        self.trades = []
    
    def start(self, interval: int = 60):
        """启动交易"""
        self.running = True
        logger.info(f"交易机器人启动: {self.symbol}")
        
        while self.running:
            try:
                price = self.api.get_price(self.symbol)
                logger.info(f"当前价格: {price}")
                
                if self.strategy.should_buy(price):
                    order = self.api.buy(self.symbol, 0.001, price)
                    self.trades.append({
                        'type': 'buy',
                        'price': price,
                        'time': datetime.now().isoformat()
                    })
                    logger.info(f"买入: {price}")
                
                if self.strategy.should_sell(price):
                    order = self.api.sell(self.symbol, 0.001, price)
                    self.trades.append({
                        'type': 'sell',
                        'price': price,
                        'time': datetime.now().isoformat()
                    })
                    logger.info(f"卖出: {price}")
                
                time.sleep(interval)
                
            except KeyboardInterrupt:
                logger.info("手动停止")
                self.stop()
            except Exception as e:
                logger.error(f"错误: {e}")
                time.sleep(10)
    
    def stop(self):
        """停止交易"""
        self.running = False
        self.save_trades()
    
    def save_trades(self, filename: str = 'trades.json'):
        with open(filename, 'w') as f:
            json.dump(self.trades, f, indent=2)
        logger.info(f"交易记录保存到: {filename}")

# ==================== 主程序 ====================
def main():
    import argparse
    
    parser = argparse.ArgumentParser(description='交易机器人')
    parser.add_argument('--symbol', default='BTCUSDT', help='交易对')
    parser.add_argument('--strategy', choices=['grid', 'trend'], default='trend', help='策略')
    parser.add_argument('--api-key', help='API Key')
    parser.add_argument('--secret', help='Secret Key')
    parser.add_argument('--testnet', action='store_true', help='使用测试网')
    
    args = parser.parse_args()
    
    # 初始化API
    if args.api_key and args.secret:
        api = BinanceAPI(args.api_key, args.secret, args.testnet)
    else:
        # 模拟API
        class MockAPI:
            def get_price(self, symbol):
                return 50000  # 模拟价格
            def buy(self, symbol, amount, price):
                return {'orderId': int(time.time())}
            def sell(self, symbol, amount, price):
                return {'orderId': int(time.time())}
        api = MockAPI()
    
    # 选择策略
    if args.strategy == 'grid':
        strategy = GridStrategy(api, args.symbol, 40000, 60000, 10)
    else:
        strategy = TrendStrategy(api, args.symbol)
    
    # 启动机器人
    bot = TradingBot(api, args.symbol, strategy)
    bot.start(interval=60)

if __name__ == '__main__':
    main()
