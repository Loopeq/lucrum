from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Proxy
    proxy_list: str = ""
    webshare_proxy_user: str = ""
    webshare_proxy_pass: str = ""
    webshare_api_key: str = ""
    http_cache_dir: str = ".cache/http"

    # Market fees
    skinport_sell_fee: float = 0.08
    skinport_high_tier_sell_fee: float = 0.06
    skinport_high_tier_threshold: float = 1000.0
    marketcsgo_sell_fee: float = 0.02
    marketcsgo_withdraw_fee: float = 0.0
    waxpeer_sell_fee: float = 0.05
    waxpeer_withdraw_fee: float = 0.0
    waxpeer_price_divisor: float = 1000.0
    csfloat_sell_fee: float = 0.02
    csfloat_withdraw_fee: float = 0.01
    dmarket_sell_fee: float = 0.02
    dmarket_withdraw_fee: float = 0.02
    whitemarket_sell_fee: float = 0.03
    whitemarket_withdraw_fee: float = 0.0
    whitemarket_sort_field: str = "POPULARITY"
    whitemarket_sort_type: str = "DESC"
    whitemarket_max_pages: int = 10
    whitemarket_page_size: int = 100
    whitemarket_is_weapon_and_gear: bool = True
    bitskins_sell_fee: float = 0.05
    bitskins_withdraw_fee: float = 0.0
    steam_sell_fee: float = 0.15
    steam_cash_ratio: float = 0.72

    # Fetch parameters
    currency: str = "USD"
    csfloat_pages: int = 3
    dmarket_limit: int = 100
    skinport_enabled: bool = True
    skinport_allow_as_buy: bool = False
    skinport_items_cache_ttl_sec: int = 300
    skinport_sales_history_cache_ttl_sec: int = 300
    skinport_out_of_stock_cache_ttl_sec: int = 3600
    inventory_cache_dir: str = ".cache/inventory"
    inventory_cache_ttl_sec: int = 300
    skinport_sell_min_7d_volume: int = 1
    skinport_sell_min_30d_volume: int = 3
    skinport_out_of_stock_enabled: bool = True
    skinport_out_of_stock_min_90d_sales: int = 3
    marketcsgo_enabled: bool = True
    marketcsgo_sell_min_buy_order_lots: int = 2
    marketcsgo_sell_min_popularity_7d: int = 2
    csfloat_enabled: bool = True
    sell_min_quantity: int = 3

    # API
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    api_reload: bool = False
    api_secure_cookies: bool = False
    api_session_cookie_name: str = "lucrum_session"
    api_session_secret: str = "lucrum-dev-session-secret"
    api_cors_origins: str = (
        "http://localhost:3000,"
        "http://127.0.0.1:3000,"
        "http://localhost:3001,"
        "http://127.0.0.1:3001,"
        "http://localhost:3010,"
        "http://127.0.0.1:3010"
    )
    frontend_url: str = "http://127.0.0.1:3010/inventory"

    # SteamApis / Steam auth
    steam_api_key: str = ""
    steam_openid_realm: str = ""
    steam_openid_return_url: str = ""

    # DMarket API keys
    dmarket_api_key: str = ""
    dmarket_api_secret: str = ""

    # API keys
    waxpeer_api_key: str = ""

    # Database
    database_url: str = "postgresql+asyncpg://lucrum:lucrum@localhost:5432/lucrum"

    # Redis
    redis_url: str = "redis://localhost:6379/0"
    market_cache_ttl_sec: int = 600

    # Worker
    worker_market_fetch_interval_sec: int = 540
    
    model_config = {"env_prefix": "LUCRUM_", "env_file": ".env", "extra": "ignore"}


settings = Settings()
