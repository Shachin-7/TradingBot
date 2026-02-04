# trading_bot.py
import os
import logging
import json
from datetime import datetime
from typing import Optional, Dict, Any
import argparse
from dataclasses import dataclass
from enum import Enum
import time

# Third-party imports
import requests
from colorama import init, Fore, Style
from dotenv import load_dotenv
import pandas as pd
from tabulate import tabulate

# Initialize colorama for colored output
init(autoreset=True)

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('trading_bot.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


class OrderSide(Enum):
    BUY = "BUY"
    SELL = "SELL"


class OrderType(Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"
    STOP_LIMIT = "STOP_LIMIT"


class BinanceFuturesClient:
    """Binance Futures Testnet API Client"""
    
    def __init__(self):
        self.base_url = "https://testnet.binancefuture.com"
        self.api_key = os.getenv("BINANCE_API_KEY", "").strip()
        self.secret_key = os.getenv("BINANCE_SECRET_KEY", "").strip()
        
        if not self.api_key or not self.secret_key:
            raise ValueError("API credentials not found in environment variables")
        
        self.session = requests.Session()
        self.session.headers.update({
            "X-MBX-APIKEY": self.api_key,
            "Content-Type": "application/json"
        })
        
        # Calculate time offset with server
        self.time_offset = self._calculate_time_offset()
        logger.info(f"Server time offset calculated: {self.time_offset}ms")

    def _calculate_time_offset(self) -> int:
        """Calculate offset between local time and server time"""
        try:
            response = requests.get(f"{self.base_url}/fapi/v1/time")
            server_time = response.json()["serverTime"]
            local_time = int(time.time() * 1000)
            return server_time - local_time
        except Exception as e:
            logger.error(f"Failed to calculate time offset: {str(e)}")
            return 0
    
    def _get_timestamp(self):
        return int(time.time() * 1000) + self.time_offset
    
    def _sign_request(self, query_string: str) -> str:
        """Generate signature for authenticated requests"""
        import hashlib
        import hmac
        
        signature = hmac.new(
            self.secret_key.encode('utf-8'),
            query_string.encode('utf-8'),
            hashlib.sha256
        ).hexdigest()
        return signature
    
    def place_market_order(self, symbol: str, side: OrderSide, quantity: float) -> Dict:
        """Place a market order"""
        params = {
            "symbol": symbol,
            "side": side.value,
            "type": "MARKET",
            "quantity": quantity,
            "timestamp": self._get_timestamp(),
            "recvWindow": 5000
        }
        
        return self._place_order(params)
    
    def place_limit_order(self, symbol: str, side: OrderSide, quantity: float, price: float) -> Dict:
        """Place a limit order"""
        params = {
            "symbol": symbol,
            "side": side.value,
            "type": "LIMIT",
            "timeInForce": "GTC",
            "quantity": quantity,
            "price": price,
            "timestamp": self._get_timestamp(),
            "recvWindow": 5000
        }
        
        return self._place_order(params)
    
    def place_stop_limit_order(self, symbol: str, side: OrderSide, quantity: float, 
                              price: float, stop_price: float) -> Dict:
        """Place a stop-limit order"""
        params = {
            "symbol": symbol,
            "side": side.value,
            "type": "STOP",
            "quantity": quantity,
            "price": price,
            "stopPrice": stop_price,
            "timestamp": self._get_timestamp(),
            "recvWindow": 5000
        }
        
        return self._place_order(params)
    
    def _place_order(self, params: Dict) -> Dict:
        """Execute order placement"""
        try:
            from urllib.parse import urlencode
            # Generate query string and signature
            query_string = urlencode(params)
            signature = self._sign_request(query_string)
            
            # Log request
            logger.info(f"Placing order: {query_string}&signature={signature}")
            print(f"{Fore.CYAN}[REQUEST] Placing order...")
            
            # Make API call
            response = self.session.post(
                f"{self.base_url}/fapi/v1/order?{query_string}&signature={signature}"
            )
            
            # Log response
            logger.info(f"API Response: {response.status_code} - {response.text}")
            
            if response.status_code == 200:
                return response.json()
            else:
                error_msg = f"API Error: {response.status_code} - {response.text}"
                logger.error(error_msg)
                raise Exception(error_msg)
                
        except Exception as e:
            logger.error(f"Error placing order: {str(e)}")
            raise
    
    def get_order_status(self, symbol: str, order_id: str) -> Dict:
        """Check order status"""
        from urllib.parse import urlencode
        params = {
            "symbol": symbol,
            "orderId": order_id,
            "timestamp": self._get_timestamp()
        }
        
        query_string = urlencode(params)
        signature = self._sign_request(query_string)
        
        response = self.session.get(
            f"{self.base_url}/fapi/v1/order?{query_string}&signature={signature}"
        )
        
        if response.status_code == 200:
            return response.json()
        else:
            raise Exception(f"Failed to get order status: {response.text}")
    
    def get_exchange_info(self, symbol: str = None) -> Dict:
        """Get exchange information"""
        url = f"{self.base_url}/fapi/v1/exchangeInfo"
        if symbol:
            url = f"{url}?symbol={symbol}"
        
        response = self.session.get(url)
        return response.json()
    
    def get_price(self, symbol: str) -> float:
        """Get current price for a symbol"""
        response = self.session.get(
            f"{self.base_url}/fapi/v1/ticker/price",
            params={"symbol": symbol}
        )
        data = response.json()
        return float(data["price"])


class TradingBot:
    """Main Trading Bot Class"""
    
    def __init__(self):
        try:
            self.client = BinanceFuturesClient()
            logger.info("Trading Bot initialized successfully")
        except Exception as e:
            logger.error(f"Failed to initialize trading bot: {str(e)}")
            raise
    
    def validate_input(self, symbol: str, side: str, order_type: str, 
                      quantity: float, price: Optional[float] = None,
                      stop_price: Optional[float] = None) -> bool:
        """Validate user input"""
        try:
            # Validate symbol
            exchange_info = self.client.get_exchange_info()
            valid_symbols = [s["symbol"] for s in exchange_info["symbols"]]
            
            if symbol not in valid_symbols:
                print(f"{Fore.RED}Error: Invalid symbol '{symbol}'. Available symbols: {valid_symbols[:5]}...")
                return False
            
            # Validate side
            if side.upper() not in ["BUY", "SELL"]:
                print(f"{Fore.RED}Error: Side must be 'BUY' or 'SELL'")
                return False
            
            # Validate order type
            if order_type.upper() not in ["MARKET", "LIMIT", "STOP_LIMIT"]:
                print(f"{Fore.RED}Error: Order type must be 'MARKET', 'LIMIT', or 'STOP_LIMIT'")
                return False
            
            # Validate quantity
            if quantity <= 0:
                print(f"{Fore.RED}Error: Quantity must be positive")
                return False
            
            # Validate price for LIMIT and STOP_LIMIT orders
            if order_type.upper() in ["LIMIT", "STOP_LIMIT"] and price is None:
                print(f"{Fore.RED}Error: Price is required for LIMIT and STOP_LIMIT orders")
                return False
            
            # Validate stop price for STOP_LIMIT orders
            if order_type.upper() == "STOP_LIMIT" and stop_price is None:
                print(f"{Fore.RED}Error: Stop price is required for STOP_LIMIT orders")
                return False
            
            return True
            
        except Exception as e:
            logger.error(f"Validation error: {str(e)}")
            print(f"{Fore.RED}Validation error: {str(e)}")
            return False
    
    def place_order(self, symbol: str, side: str, order_type: str, 
                   quantity: float, price: Optional[float] = None,
                   stop_price: Optional[float] = None) -> Dict:
        """Place an order with validation"""
        try:
            # Convert side to enum
            side_enum = OrderSide.BUY if side.upper() == "BUY" else OrderSide.SELL
            
            # Get current price for reference
            current_price = self.client.get_price(symbol)
            print(f"{Fore.YELLOW}Current {symbol} price: ${current_price:.2f}")
            
            # Place order based on type
            if order_type.upper() == "MARKET":
                result = self.client.place_market_order(symbol, side_enum, quantity)
                
            elif order_type.upper() == "LIMIT":
                result = self.client.place_limit_order(symbol, side_enum, quantity, price)
                
            elif order_type.upper() == "STOP_LIMIT":
                result = self.client.place_stop_limit_order(symbol, side_enum, quantity, price, stop_price)
            
            # Display result
            self._display_order_result(result, symbol, current_price)
            
            return result
            
        except Exception as e:
            error_msg = f"Failed to place order: {str(e)}"
            logger.error(error_msg)
            print(f"{Fore.RED}{error_msg}")
            raise
    
    def _display_order_result(self, result: Dict, symbol: str, current_price: float):
        """Display order result in a formatted way"""
        print(f"\n{Fore.GREEN}{'='*60}")
        print(f"{Fore.GREEN}ORDER PLACED SUCCESSFULLY")
        print(f"{Fore.GREEN}{'='*60}")
        
        # Create display table
        display_data = []
        
        if 'orderId' in result:
            display_data.append(["Order ID", result['orderId']])
        if 'symbol' in result:
            display_data.append(["Symbol", result['symbol']])
        if 'side' in result:
            display_data.append(["Side", result['side']])
        if 'type' in result:
            display_data.append(["Type", result['type']])
        if 'origQty' in result:
            display_data.append(["Quantity", result['origQty']])
        if 'price' in result and result['price']:
            display_data.append(["Price", f"${float(result['price']):.2f}"])
        if 'stopPrice' in result and result['stopPrice']:
            display_data.append(["Stop Price", f"${float(result['stopPrice']):.2f}"])
        if 'status' in result:
            display_data.append(["Status", result['status']])
        if 'executedQty' in result:
            display_data.append(["Executed Qty", result['executedQty']])
        if 'avgPrice' in result and result['avgPrice']:
            display_data.append(["Avg Price", f"${float(result['avgPrice']):.2f}"])
        if 'clientOrderId' in result:
            display_data.append(["Client Order ID", result['clientOrderId']])
        
        # Add current market price
        display_data.append(["Current Market Price", f"${current_price:.2f}"])
        
        # Print table
        print(tabulate(display_data, headers=["Field", "Value"], tablefmt="grid"))
        
        # Add color-coded status
        if result.get('status') == 'NEW':
            print(f"\n{Fore.YELLOW}Status: {result['status']} - Order is waiting to be filled")
        elif result.get('status') == 'FILLED':
            print(f"\n{Fore.GREEN}Status: {result['status']} - Order has been completely filled")
        elif result.get('status') == 'PARTIALLY_FILLED':
            print(f"\n{Fore.CYAN}Status: {result['status']} - Order has been partially filled")
        
        print(f"{Fore.GREEN}{'='*60}\n")
    
    def get_account_balance(self):
        """Get account balance"""
        try:
            params = {
                "timestamp": self.client._get_timestamp()
            }
            params["signature"] = self.client._sign_request(params)
            
            response = self.client.session.get(
                f"{self.client.base_url}/fapi/v2/balance",
                params=params
            )
            
            if response.status_code == 200:
                balances = response.json()
                # Filter for USDT balance
                usdt_balance = next((b for b in balances if b['asset'] == 'USDT'), None)
                
                if usdt_balance:
                    print(f"\n{Fore.CYAN}{'='*60}")
                    print(f"{Fore.CYAN}ACCOUNT BALANCE")
                    print(f"{Fore.CYAN}{'='*60}")
                    
                    balance_data = [
                        ["Asset", usdt_balance['asset']],
                        ["Balance", f"${float(usdt_balance['balance']):.2f}"],
                        ["Available", f"${float(usdt_balance['availableBalance']):.2f}"],
                        ["Cross Wallet", f"${float(usdt_balance['crossWalletBalance']):.2f}"]
                    ]
                    
                    print(tabulate(balance_data, tablefmt="grid"))
                    print(f"{Fore.CYAN}{'='*60}\n")
                    
                return balances
        except Exception as e:
            logger.error(f"Failed to get balance: {str(e)}")
            print(f"{Fore.RED}Failed to get balance: {str(e)}")


def enhanced_cli():
    """Enhanced CLI with menus and prompts"""
    import sys
    
    print(f"{Fore.CYAN}{'='*60}")
    print(f"{Fore.CYAN}{' ' * 20}TRADING BOT v1.0")
    print(f"{Fore.CYAN}{'='*60}")
    
    bot = None
    try:
        bot = TradingBot()
        print(f"{Fore.GREEN}✓ Connected to Binance Futures Testnet\n")
    except Exception as e:
        print(f"{Fore.RED}✗ Failed to initialize: {str(e)}")
        print(f"{Fore.YELLOW}Please ensure you have:")
        print(f"  1. Created .env file with BINANCE_API_KEY and BINANCE_SECRET_KEY")
        print(f"  2. Activated Binance Futures Testnet account")
        print(f"  3. Generated API credentials with trading permissions")
        sys.exit(1)
    
    while True:
        print(f"\n{Fore.YELLOW}Main Menu:")
        print(f"  1. Place Market Order")
        print(f"  2. Place Limit Order")
        print(f"  3. Place Stop-Limit Order")
        print(f"  4. Check Account Balance")
        print(f"  5. Check Order Status")
        print(f"  6. View Available Symbols")
        print(f"  7. Exit")
        
        choice = input(f"\n{Fore.WHITE}Enter choice (1-7): ").strip()
        
        if choice == "1":
            # Market Order
            print(f"\n{Fore.CYAN}Market Order Setup:")
            symbol = input(f"{Fore.WHITE}Symbol (e.g., BTCUSDT): ").strip().upper()
            side = input(f"{Fore.WHITE}Side (BUY/SELL): ").strip().upper()
            quantity = float(input(f"{Fore.WHITE}Quantity: ").strip())
            
            if bot.validate_input(symbol, side, "MARKET", quantity):
                bot.place_order(symbol, side, "MARKET", quantity)
        
        elif choice == "2":
            # Limit Order
            print(f"\n{Fore.CYAN}Limit Order Setup:")
            symbol = input(f"{Fore.WHITE}Symbol (e.g., BTCUSDT): ").strip().upper()
            side = input(f"{Fore.WHITE}Side (BUY/SELL): ").strip().upper()
            quantity = float(input(f"{Fore.WHITE}Quantity: ").strip())
            price = float(input(f"{Fore.WHITE}Price: ").strip())
            
            if bot.validate_input(symbol, side, "LIMIT", quantity, price):
                bot.place_order(symbol, side, "LIMIT", quantity, price)
        
        elif choice == "3":
            # Stop-Limit Order
            print(f"\n{Fore.CYAN}Stop-Limit Order Setup:")
            symbol = input(f"{Fore.WHITE}Symbol (e.g., BTCUSDT): ").strip().upper()
            side = input(f"{Fore.WHITE}Side (BUY/SELL): ").strip().upper()
            quantity = float(input(f"{Fore.WHITE}Quantity: ").strip())
            price = float(input(f"{Fore.WHITE}Limit Price: ").strip())
            stop_price = float(input(f"{Fore.WHITE}Stop Price: ").strip())
            
            if bot.validate_input(symbol, side, "STOP_LIMIT", quantity, price, stop_price):
                bot.place_order(symbol, side, "STOP_LIMIT", quantity, price, stop_price)
        
        elif choice == "4":
            # Check Balance
            bot.get_account_balance()
        
        elif choice == "5":
            # Check Order Status
            print(f"\n{Fore.CYAN}Check Order Status:")
            symbol = input(f"{Fore.WHITE}Symbol: ").strip().upper()
            order_id = input(f"{Fore.WHITE}Order ID: ").strip()
            
            try:
                status = bot.client.get_order_status(symbol, order_id)
                print(f"\n{Fore.GREEN}Order Status:")
                for key, value in status.items():
                    print(f"  {key}: {value}")
            except Exception as e:
                print(f"{Fore.RED}Error: {str(e)}")
        
        elif choice == "6":
            # View Available Symbols
            print(f"\n{Fore.CYAN}Fetching available symbols...")
            try:
                exchange_info = bot.client.get_exchange_info()
                symbols = [s["symbol"] for s in exchange_info["symbols"] 
                          if s["symbol"].endswith("USDT")]
                
                print(f"\n{Fore.GREEN}Available USDT-M Futures Symbols ({len(symbols)}):")
                for i in range(0, len(symbols), 5):
                    print("  " + "  ".join(symbols[i:i+5]))
            except Exception as e:
                print(f"{Fore.RED}Error fetching symbols: {str(e)}")
        
        elif choice == "7":
            print(f"\n{Fore.GREEN}Thank you for using Trading Bot. Goodbye!")
            break
        
        else:
            print(f"{Fore.RED}Invalid choice. Please enter a number between 1-7.")


def simple_cli():
    """Simple command-line interface for direct execution"""
    parser = argparse.ArgumentParser(description="Binance Futures Trading Bot")
    
    parser.add_argument("--symbol", type=str, required=True, help="Trading symbol (e.g., BTCUSDT)")
    parser.add_argument("--side", type=str, choices=["BUY", "SELL"], required=True, help="Order side")
    parser.add_argument("--type", type=str, choices=["MARKET", "LIMIT", "STOP_LIMIT"], 
                       required=True, help="Order type")
    parser.add_argument("--quantity", type=float, required=True, help="Order quantity")
    parser.add_argument("--price", type=float, help="Limit price (required for LIMIT and STOP_LIMIT)")
    parser.add_argument("--stop-price", type=float, help="Stop price (required for STOP_LIMIT)")
    parser.add_argument("--interactive", action="store_true", help="Launch interactive mode")
    
    args = parser.parse_args()
    
    if args.interactive:
        enhanced_cli()
        return
    
    # Validate inputs
    bot = TradingBot()
    
    if not bot.validate_input(
        args.symbol, args.side, args.type, 
        args.quantity, args.price, args.stop_price
    ):
        return
    
    # Place order
    bot.place_order(
        symbol=args.symbol,
        side=args.side,
        order_type=args.type,
        quantity=args.quantity,
        price=args.price,
        stop_price=args.stop_price
    )


if __name__ == "__main__":
    # Check if arguments are provided
    import sys
    
    if len(sys.argv) > 1:
        # Use simple CLI with arguments
        simple_cli()
    else:
        # Launch enhanced interactive mode
        enhanced_cli()