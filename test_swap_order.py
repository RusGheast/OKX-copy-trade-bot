import okx.Trade as Trade
import okx.Account as Account
import os
import okx.MarketData as MarketData


# API initialization


flag = "1"  # Production trading:0 , demo trading:1

marketDataAPI =  MarketData.MarketAPI(flag=flag)

# Retrieve the recent transactions of an instrument from the last 3 months with pagination
result = marketDataAPI.get_history_trades(
    instId="BTC-USD-SWAP"
)
print(result)