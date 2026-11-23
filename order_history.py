import asyncio
import logging
import time
from datetime import datetime, timedelta
from typing import Dict, List, Set
import config

logger = logging.getLogger('order_history')

class OrderHistoryTracker:
    def __init__(self, okx_client):
        self.client = okx_client
        self.processed_orders: Set[str] = set()
        self.last_check_time = int(time.time() * 1000) - config.HISTORY_LOOKBACK_MINUTES * 60 * 1000
        
    async def get_recent_orders(self) -> List[Dict]:
        """Получить недавние ордера мастер-аккаунта"""
        try:
            end_time = int(time.time() * 1000)
            start_time = self.last_check_time
            
            # Получаем историю ордеров
            result = self.client.trade.get_order_history(
                instType='SWAP',
                state='filled',
                begin=str(start_time),
                end=str(end_time)
            )
            
            if result['code'] == '0':
                orders = result['data']
                # Обновляем время последней проверки
                self.last_check_time = end_time
                return orders
            else:
                logger.error(f"Error getting order history: {result['msg']}")
                return []
                
        except Exception as e:
            logger.error(f"Exception in get_recent_orders: {e}")
            return []
    
    async def get_new_orders(self) -> List[Dict]:
        """Получить только новые, еще не обработанные ордера"""
        recent_orders = await self.get_recent_orders()
        new_orders = []
        
        for order in recent_orders:
            order_id = order['ordId']
            if order_id not in self.processed_orders:
                new_orders.append(order)
                self.processed_orders.add(order_id)
                logger.info(f"New order found: {order_id} - {order['instId']} {order['side']} {order['sz']}")
        
        return new_orders
    
    def filter_valid_orders(self, orders: List[Dict]) -> List[Dict]:
        """Фильтрация валидных ордеров для копирования"""
        valid_orders = []
        
        for order in orders:
            # Пропускаем отмененные или неисполненные ордера
            if order['state'] != 'filled':
                continue
                
            # Пропускаем ордера с нулевым размером
            if float(order.get('sz', 0)) <= 0:
                continue
                
            # Пропускаем close-only ордера (если есть такой флаг)
            if order.get('reduceOnly', 'false') == 'true':
                continue
                
            valid_orders.append(order)
            
        return valid_orders
    
    async def get_orders_to_copy(self) -> List[Dict]:
        """Получить ордера для копирования"""
        new_orders = await self.get_new_orders()
        return self.filter_valid_orders(new_orders)