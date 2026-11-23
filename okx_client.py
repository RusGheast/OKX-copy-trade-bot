import okx.PublicData as PublicData
import okx.Trade as Trade
import okx.Account as Account
import okx.MarketData as MarketData
import asyncio
import logging
import config
import math
import decimal
import time
from datetime import datetime, timedelta
from typing import Dict, List, Set, Optional

logger = logging.getLogger('okx_client')

class OrderHistoryTracker:
    def __init__(self, okx_client):
        self.client = okx_client
        self.processed_orders: Set[str] = set()
        self.last_check_time = int(time.time() * 1000) - 300000  # 5 минут назад
        
    async def get_recent_orders(self) -> List[Dict]:
        """Получить недавние исполненные ордера"""
        try:
            # Используем get_orders_history для получения истории ордеров
            result = self.client.trade.get_orders_history(
                instType='SWAP',
                state='filled',
                limit='100'
            )
            
            if result['code'] == '0':
                orders = result['data']
                logger.info(f"Found {len(orders)} orders in history")
                
                # Фильтруем только новые ордера (после last_check_time)
                new_orders = []
                for order in orders:
                    fill_time = int(order.get('fillTime', order.get('cTime', 0)))
                    if fill_time > self.last_check_time:
                        new_orders.append(order)
                
                # Обновляем время последней проверки
                if new_orders:
                    latest_time = max(int(order.get('fillTime', order.get('cTime', 0))) for order in new_orders)
                    self.last_check_time = latest_time
                    logger.info(f"Found {len(new_orders)} new orders since last check")
                
                return new_orders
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
                logger.info(f"New order to process: {order_id} - {order['instId']} {order['side']} {order.get('accFillSz', '0')}")
        
        logger.info(f"Total new orders to process: {len(new_orders)}")
        return new_orders
    
    def filter_valid_orders(self, orders: List[Dict]) -> List[Dict]:
        """Фильтрация валидных ордеров для копирования"""
        valid_orders = []
        
        for order in orders:
            # Пропускаем ордера с нулевым исполненным размером
            acc_fill_sz = float(order.get('accFillSz', 0))
            if acc_fill_sz <= 0:
                continue
                
            # Пропускаем close-only ордера (их не нужно копировать)
            if order.get('reduceOnly', 'false') == 'true':
                continue
                
            # Пропускаем отмененные ордера
            if order.get('state') == 'canceled':
                continue
                
            valid_orders.append(order)
            
        return valid_orders
    
    async def get_orders_to_copy(self) -> List[Dict]:
        """Получить ордера для копирования"""
        new_orders = await self.get_new_orders()
        return self.filter_valid_orders(new_orders)
    
    def clear_processed_orders(self):
        """Очистить историю обработанных ордеров"""
        self.processed_orders.clear()
        self.last_check_time = int(time.time() * 1000) - 300000  # Сбрасываем на 5 минут назад
        logger.info("Processed orders history cleared")

class OKXClient:
    def __init__(self, api_key: str, api_secret: str, passphrase: str, is_demo: bool = False):
        self.api_key = api_key
        self.api_secret = api_secret
        self.passphrase = passphrase
        self.is_demo = is_demo
        
        flag = '1' if is_demo else '0'
        mode = "DEMO" if is_demo else "REAL"
        logger.info(f"Initializing OKX client in {mode} mode")

        self.public_data = PublicData.PublicAPI(flag=flag)
        self.trade = Trade.TradeAPI(api_key, api_secret, passphrase, False, flag)
        self.account = Account.AccountAPI(api_key, api_secret, passphrase, False, flag)

        self.instrument_cache = {}
        self.order_history = OrderHistoryTracker(self)

    async def get_position_size(self, inst_id: str):
        """Получить размер конкретной позиции"""
        try:
            positions = await self.get_swap_positions()
            for pos in positions:
                if pos['instId'] == inst_id and float(pos.get('pos', 0)) != 0:
                    return float(pos.get('pos', 0))
            return 0.0
        except Exception as e:
            logger.error(f"Error getting position size: {e}")
            return 0.0

    def precise_round(self, number, precision=8):
        """Точное округление для избежания ошибок с плавающей точкой"""
        try:
            from decimal import Decimal, ROUND_HALF_UP
            return float(Decimal(str(number)).quantize(
                Decimal('1.' + '0' * precision), 
                rounding=ROUND_HALF_UP
            ))
        except:
            return round(number, precision)

    async def get_instrument_info(self, inst_id: str):
        """Получить информацию об инструменте с кэшированием"""
        if inst_id in self.instrument_cache:
            return self.instrument_cache[inst_id]
            
        try:
            result = self.public_data.get_instruments(instType='SWAP', instId=inst_id)
            if result['code'] == '0' and result['data']:
                instrument = result['data'][0]
                info = {
                    'lot_sz': float(instrument.get('lotSz', '0.01')),
                    'min_sz': float(instrument.get('minSz', '0.01')),
                    'ct_val': float(instrument.get('ctVal', '1')),
                    'tick_sz': float(instrument.get('tickSz', '0.01'))
                }
                self.instrument_cache[inst_id] = info
                return info
            return {'lot_sz': 0.01, 'min_sz': 0.01, 'ct_val': 1, 'tick_sz': 0.01}
        except Exception as e:
            logger.error(f"Error getting instrument info: {e}")
            return {'lot_sz': 0.01, 'min_sz': 0.01, 'ct_val': 1, 'tick_sz': 0.01}
    
    async def round_to_lot_size(self, inst_id: str, size: float):
        """Округлить размер до допустимого кратного лоту"""
        try:
            instrument_info = await self.get_instrument_info(inst_id)
            lot_sz = instrument_info['lot_sz']

            if lot_sz <= 0 or size <= 0:
                return 0.0

            # Округляем до ближайшего кратного lot_sz
            rounded_size = round(size / lot_sz) * lot_sz

            # Проверяем минимальный размер
            min_sz = instrument_info['min_sz']
            if rounded_size < min_sz:
                # Если исходный размер близок к минимальному, используем минимальный
                if size >= min_sz * 0.5:
                    rounded_size = min_sz
                else:
                    rounded_size = 0  # Слишком маленький размер

            logger.info(f"Rounded {size} to {rounded_size} (lot size: {lot_sz}, min size: {min_sz})")
            return rounded_size

        except Exception as e:
            logger.error(f"Error rounding to lot size: {e}")
            return round(size, 6)

    async def get_swap_positions(self):
        """Получить SWAP позиции"""
        try:
            result = self.account.get_positions(instType='SWAP')
            if result['code'] == '0':
                return result['data']
            else:
                logger.error(f"Error getting positions: {result['msg']}")
                return []
        except Exception as e:
            logger.error(f"Exception in get_swap_positions: {e}")
            return []

    async def place_swap_order(self, inst_id: str, side: str, size: float, reduce_only: bool = False):
        """Разместить SWAP ордер с округлением до размера лота"""
        try:
            mode = "DEMO" if self.is_demo else "REAL"
            action = "CLOSE" if reduce_only else "OPEN"

            # Округляем размер до допустимого лота
            rounded_size = await self.round_to_lot_size(inst_id, abs(size))

            logger.info(f"[{mode}] {action} SWAP order: {inst_id} {side} {rounded_size}")

            order_params = {
                'instId': inst_id,
                'tdMode': 'cross',
                'side': side,
                'ordType': 'market',
                'sz': str(rounded_size),
                'ccy': 'USDT'
            }

            if reduce_only:
                order_params['reduceOnly'] = True

            logger.info(f"Order params: {order_params}")

            order_result = self.trade.place_order(**order_params)

            logger.info(f"Order response: {order_result}")

            if order_result.get('code') == '0':
                logger.info(f"[{mode}] SWAP order placed successfully")
                return order_result
            else:
                logger.error(f"[{mode}] SWAP order failed: {order_result.get('msg', 'Unknown error')}")
                return order_result

        except Exception as e:
            logger.error(f"Exception in place_swap_order: {e}")
            return {'code': '1', 'msg': str(e)}

    async def close_swap_position(self, inst_id: str):
        """Закрыть SWAP позицию"""
        try:
            mode = "DEMO" if self.is_demo else "REAL"
            logger.info(f"[{mode}] Closing SWAP position: {inst_id}")
            
            close_params = {
                'instId': inst_id,
                'mgnMode': 'cross',
                'ccy': 'USDT'
            }
            
            close_result = self.trade.close_positions(**close_params)
            
            logger.info(f"Close position response: {close_result}")
            
            if close_result.get('code') == '0':
                logger.info(f"[{mode}] SWAP position closed successfully")
            else:
                logger.error(f"[{mode}] SWAP position close failed: {close_result.get('msg', 'Unknown error')}")
                
            return close_result
        except Exception as e:
            logger.error(f"Exception in close_swap_position: {e}")
            return {'code': '1', 'msg': str(e)}

    async def get_balance(self):
        """Получить баланс USDT"""
        try:
            result = self.account.get_account_balance(ccy='USDT')
            
            if result['code'] == '0':
                balance_data = result['data'][0]
                if 'details' in balance_data and balance_data['details']:
                    balance = float(balance_data['details'][0]['availBal'])
                else:
                    balance = float(balance_data['availBal'])
                
                mode = "DEMO" if self.is_demo else "REAL"
                logger.info(f"[{mode}] Balance: {balance:.2f} USDT")
                return balance
            else:
                logger.error(f"Balance error: {result['msg']}")
                return 0.0
                
        except Exception as e:
            logger.error(f"Exception in get_balance: {e}")
            return 0.0

    async def set_leverage(self, inst_id: str, leverage: int = 20):
        """Установить кредитное плечо"""
        try:
            mode = "DEMO" if self.is_demo else "REAL"
            logger.info(f"[{mode}] Setting leverage for {inst_id}: {leverage}x")
            
            leverage_result = self.account.set_leverage(
                instId=inst_id,
                lever=str(leverage),
                mgnMode='cross'
            )
            
            logger.info(f"Leverage response: {leverage_result}")
            
            if leverage_result.get('code') == '0':
                logger.info(f"[{mode}] Leverage set successfully")
            else:
                logger.warning(f"[{mode}] Leverage setting failed: {leverage_result.get('msg', 'Unknown error')}")
                
            return leverage_result
        except Exception as e:
            logger.error(f"Exception in set_leverage: {e}")
            return {'code': '1', 'msg': str(e)}

class CopyTradeManager:
    def __init__(self):
        self.master_client = OKXClient(
            config.MASTER_API_KEY,
            config.MASTER_API_SECRET,
            config.MASTER_API_PASSPHRASE,
            config.DEMO_MODE
        )
        self.follower_client = OKXClient(
            config.FOLLOWER_API_KEY,
            config.FOLLOWER_API_SECRET,
            config.FOLLOWER_API_PASSPHRASE,
            config.DEMO_MODE
        )
        self.is_running = False
        self.check_interval = config.CHECK_INTERVAL
        
        mode = "DEMO" if config.DEMO_MODE else "REAL"
        logger.info(f"CopyTradeManager initialized in {mode} mode")

    async def copy_order(self, order_data: Dict, telegram_bot=None):
        """Скопировать конкретный ордер"""
        try:
            inst_id = order_data['instId']
            side = order_data['side']
            order_id = order_data['ordId']
            
            # Используем исполненный размер
            size = float(order_data.get('accFillSz', order_data.get('sz', '0')))
            
            mode = "DEMO" if config.DEMO_MODE else "REAL"
            
            if size <= 0:
                logger.warning(f"Skipping zero size order: {order_id}")
                return False
            
            # Устанавливаем плечо
            await self.follower_client.set_leverage(inst_id, 20)
            
            # Округляем размер
            rounded_size = await self.follower_client.round_to_lot_size(inst_id, size)
            
            if rounded_size <= 0:
                logger.warning(f"Skipping zero size order after rounding: {order_id}")
                return False
            
            # Определяем, является ли ордер закрывающим
            reduce_only = await self.is_close_order(inst_id, side, rounded_size)
            
            logger.info(f"Order {order_id}: side={side}, size={rounded_size}, reduce_only={reduce_only}")
            
            # Размещаем ордер
            result = await self.follower_client.place_swap_order(
                inst_id, side, rounded_size, reduce_only
            )
            
            if result.get('code') == '0':
                # Отправляем уведомление
                action_type = "ЗАКРЫТИЕ" if reduce_only else "ОТКРЫТИЕ"
                side_emoji = "🟢" if side == 'buy' else "🔴"
                side_text = "ЛОНГ" if side == 'buy' else "ШОРТ"
                
                message = (
                    f"{side_emoji} [{mode}] СКОПИРОВАН ОРДЕР:\n"
                    f"Инструмент: {inst_id}\n"
                    f"Тип: {action_type} {side_text}\n"
                    f"Размер: {rounded_size:.4f}\n"
                    f"Оригинальный ордер: {order_id[:8]}...\n"
                    f"ReduceOnly: {reduce_only}"
                )
                
                if telegram_bot:
                    await telegram_bot.send_log_message(message)
                
                logger.info(f"Successfully copied order {order_id} (reduceOnly: {reduce_only})")
                return True
            else:
                error_msg = f"Failed to copy order {order_id}: {result.get('msg', 'Unknown error')}"
                logger.error(error_msg)
                if telegram_bot:
                    await telegram_bot.send_log_message(f"❌ Ошибка копирования: {error_msg}")
                return False
                
        except Exception as e:
            error_msg = f"Error copying order {order_data.get('ordId', 'unknown')}: {e}"
            logger.error(error_msg)
            if telegram_bot:
                await telegram_bot.send_log_message(f"❌ Ошибка копирования: {error_msg}")
            return False

    async def is_close_order(self, inst_id: str, side: str, size: float) -> bool:
        """Определить, является ли ордер закрывающим"""
        try:
            # Получаем текущие позиции фоловера
            positions = await self.follower_client.get_swap_positions()
            
            logger.info(f"Checking if order is close order for {inst_id}, side={side}")
            
            for pos in positions:
                if pos['instId'] == inst_id:
                    pos_size = float(pos.get('pos', 0))
                    logger.info(f"Current position for {inst_id}: {pos_size}")
                    
                    # Если есть открытая LONG позиция и ордер на продажу
                    if pos_size > 0.001 and side == 'sell':
                        logger.info(f"Detected CLOSE order: LONG position {pos_size} + SELL order")
                        return True
                    
                    # Если есть открытая SHORT позиция и ордер на покупку
                    elif pos_size < -0.001 and side == 'buy':
                        logger.info(f"Detected CLOSE order: SHORT position {pos_size} + BUY order")
                        return True
            
            logger.info(f"Order is OPEN order (no matching position found)")
            return False
            
        except Exception as e:
            logger.error(f"Error determining close order: {e}")
            return False

    async def execute_copy_trading(self, telegram_bot=None):
        """Основной метод копирования по истории ордеров"""
        if not self.is_running:
            return
    
        try:
            # Получаем новые ордера для копирования
            orders_to_copy = await self.master_client.order_history.get_orders_to_copy()
            
            if not orders_to_copy:
                logger.debug("No new orders to copy")
                return
            
            logger.info(f"Found {len(orders_to_copy)} new orders to copy")
            
            # Копируем ордера последовательно
            for order in orders_to_copy:
                success = await self.copy_order(order, telegram_bot)
                if success:
                    # Небольшая пауза между ордерами
                    await asyncio.sleep(1)
                else:
                    # Пауза подольше при ошибке
                    await asyncio.sleep(3)
                            
        except Exception as e:
            logger.error(f"Error in execute_copy_trading: {e}")
            import traceback
            traceback.print_exc()

    async def start_copy_trading(self, telegram_bot=None):
        """Запустить копирование торговли"""
        logger.info("Copy trading started (order history mode)")
        
        # Сначала синхронизируем текущие позиции
        await self.sync_existing_positions(telegram_bot)
        
        while self.is_running:
            try:
                await self.execute_copy_trading(telegram_bot)
                await asyncio.sleep(self.check_interval)
            except Exception as e:
                logger.error(f"Copy trading error: {e}")
                await asyncio.sleep(self.check_interval)

    async def sync_existing_positions(self, telegram_bot=None):
        """Синхронизировать существующие позиции при запуске"""
        try:
            logger.info("Syncing existing positions...")
            
            # Получаем позиции мастера
            master_positions = await self.master_client.get_swap_positions()
            logger.info(f"Master positions: {len(master_positions)}")
            
            # Получаем позиции фоловера
            follower_positions = await self.follower_client.get_swap_positions()
            logger.info(f"Follower positions: {len(follower_positions)}")
            
            # Логируем все позиции для отладки
            for i, pos in enumerate(master_positions):
                logger.info(f"Master pos {i}: {pos['instId']} {pos.get('pos', 0)}")
            
            for i, pos in enumerate(follower_positions):
                logger.info(f"Follower pos {i}: {pos['instId']} {pos.get('pos', 0)}")
            
            # Закрываем все позиции фоловера, которых нет у мастера
            for f_pos in follower_positions:
                inst_id = f_pos['instId']
                f_size = float(f_pos.get('pos', 0))
                
                # Ищем соответствующую позицию у мастера
                master_has_position = False
                master_size = 0
                for m_pos in master_positions:
                    if m_pos['instId'] == inst_id:
                        master_has_position = True
                        master_size = float(m_pos.get('pos', 0))
                        break
                
                # Если у мастера нет позиции или размеры не совпадают, закрываем у фоловера
                if (not master_has_position or abs(master_size) < 0.001) and abs(f_size) > 0.001:
                    logger.info(f"Closing extra position: {inst_id} {f_size}")
                    result = await self.follower_client.close_swap_position(inst_id)
                    if result.get('code') == '0' and telegram_bot:
                        await telegram_bot.send_log_message(f"🔴 Закрыта лишняя позиция: {inst_id}")
                    await asyncio.sleep(1)
            
            logger.info("Position sync completed")
            
        except Exception as e:
            logger.error(f"Error syncing positions: {e}")

    def stop_copy_trading(self):
        """Остановить копирование торговли"""
        self.is_running = False
        logger.info("Copy trading stopped")
        
    async def get_trading_status(self):
        """Получить статус торговли"""
        try:
            master_balance = await self.master_client.get_balance()
            follower_balance = await self.follower_client.get_balance()
            
            # Получаем позиции для отладки
            master_positions = await self.master_client.get_swap_positions()
            follower_positions = await self.follower_client.get_swap_positions()
            
            status = {
                'running': self.is_running,
                'master_balance': master_balance,
                'follower_balance': follower_balance,
                'master_positions': len(master_positions),
                'follower_positions': len(follower_positions),
                'processed_orders': len(self.master_client.order_history.processed_orders),
            }
            
            # Добавляем информацию о позициях
            for i, pos in enumerate(master_positions):
                status[f'master_pos_{i}'] = f"{pos['instId']}: {pos.get('pos', 0)}"
            
            for i, pos in enumerate(follower_positions):
                status[f'follower_pos_{i}'] = f"{pos['instId']}: {pos.get('pos', 0)}"
            
            return status
            
        except Exception as e:
            logger.error(f"Error getting trading status: {e}")
            return None

    async def clear_order_history(self):
        """Очистить историю ордеров"""
        self.master_client.order_history.clear_processed_orders()
        logger.info("Order history cleared")

    async def get_position_details(self):
        """Получить детали позиций для сравнения"""
        try:
            master_positions = await self.master_client.get_swap_positions()
            follower_positions = await self.follower_client.get_swap_positions()
            
            return {
                'master': master_positions,
                'follower': follower_positions
            }
        except Exception as e:
            logger.error(f"Error getting position details: {e}")
            return {'master': [], 'follower': []}