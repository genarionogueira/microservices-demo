#!/usr/bin/env python3
"""
Real-time Demo Script - Microservices Architecture

This demo showcases the resilience of the microservices architecture with a
persistent real-time UI that continuously displays deal processing status.

Demo Flow:
    Phase 1: Baseline (5 deals) - Normal operation, wait for all to be executed
    Phase 2: Downtime (5 deals) - Trading service offline
    Phase 3: Recovery (5 deals) - Service comes back, processes backlog

Key Features:
    - Persistent UI with time display at top
    - Real-time table showing ALL deals as they're processed
    - Live status updates
    - WebSocket subscriptions for real-time updates

Requirements:
    - ORIGINATION_ENABLED=false in docker-compose.yml
      (Prevents background auto-generation of deals during demo)
    - All services running (gateway, deals-svc, trading-svc)
    - MongoDB and Redis available

Run with: poetry run python scripts/realtime_demo.py
"""

import asyncio
import sys
import subprocess
import time
from typing import Dict, List, Optional, Any
from datetime import datetime

# Rich library for beautiful console output
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.layout import Layout
from rich.live import Live
from rich import box

# GraphQL client
import httpx
from gql import Client, gql
from gql.transport.websockets import WebsocketsTransport

# Configuration
GATEWAY_URL = "http://localhost:4000"
GRAPHQL_URL = f"{GATEWAY_URL}/graphql"
GRAPHQL_WS_URL = "ws://localhost:4000/graphql"
DEALS_HEALTH_URL = "http://localhost:8000/health"
TRADING_HEALTH_URL = "http://localhost:8001/health"
TIMEOUT = 60.0

# Global console
console = Console()


class RealtimeDemo:
    """Main demo class that manages state and UI rendering."""
    
    def __init__(self, total_deals: int = 15):
        # Pre-create empty deal slots
        self.all_deals: List[Optional[Dict[str, Any]]] = [None] * total_deals
        self.total_expected_deals = total_deals
        self.deals_created = 0
        self.current_phase = "Initializing..."
        self.phase_details = ""
        self.trading_service_status = "online"  # online, offline, recovering
        self.docker_cmd = ""
        self.running = True
        self.start_time = time.time()
        self.subscription_active = False
        self.trade_subscription_active = False
        self.trades_received = 0
        self.lock = asyncio.Lock()  # Lock for thread-safe access to all_deals
        
    async def update_deal_from_event(self, event_type: str, deal_data: Dict[str, Any]) -> None:
        """Update deal in list based on subscription event (thread-safe)."""
        deal_id = deal_data.get("id")
        status = deal_data.get("status", "")
        
        async with self.lock:
            if event_type == "ADD":
                # Check if deal already exists (avoid duplicates)
                if not any(d and d.get("id") == deal_id for d in self.all_deals if d):
                    # Find first empty slot
                    for i in range(len(self.all_deals)):
                        if self.all_deals[i] is None:
                            self.all_deals[i] = deal_data
                            self.deals_created += 1
                            break
                    else:
                        # All slots full - ignore extra deals
                        pass
            elif event_type == "UPDATE":
                # Update existing deal
                found = False
                for i, deal in enumerate(self.all_deals):
                    if deal and deal.get("id") == deal_id:
                        # Preserve trades array if it exists
                        if "trades" in self.all_deals[i]:
                            deal_data["trades"] = self.all_deals[i]["trades"]
                        self.all_deals[i] = deal_data
                        found = True
                        break
                if not found:
                    # Deal not in list yet - add it now (handles race condition)
                    for i in range(len(self.all_deals)):
                        if self.all_deals[i] is None:
                            self.all_deals[i] = deal_data
                            self.deals_created += 1
                            break
            elif event_type == "DELETE":
                # Remove deal from list (set slot to None)
                for i, deal in enumerate(self.all_deals):
                    if deal and deal.get("id") == deal_id:
                        self.all_deals[i] = None
                        self.deals_created -= 1
                        break
        
    def get_current_time(self) -> str:
        """Get current time formatted."""
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    def get_elapsed_time(self) -> str:
        """Get elapsed time since demo start."""
        elapsed = int(time.time() - self.start_time)
        minutes = elapsed // 60
        seconds = elapsed % 60
        return f"{minutes:02d}:{seconds:02d}"
    
    def render_header(self) -> Panel:
        """Render the header panel with time and phase info."""
        time_str = self.get_current_time()
        elapsed_str = self.get_elapsed_time()
        
        # Service status indicator
        if self.trading_service_status == "online":
            service_indicator = "All Services ONLINE"
            service_style = "green"
        elif self.trading_service_status == "offline":
            service_indicator = "Trading Service OFFLINE"
            service_style = "red"
        else:  # recovering
            service_indicator = "Trading Service RECOVERING"
            service_style = "yellow"
        
        header_text = (
            f"[bold cyan]{time_str}[/bold cyan]  |  "
            f"[dim]Elapsed: {elapsed_str}[/dim]  |  "
            f"[{service_style}]{service_indicator}[/{service_style}]\n\n"
            f"[bold yellow]{self.current_phase}[/bold yellow]\n"
            f"[dim]{self.phase_details}[/dim]"
        )
        
        return Panel(
            header_text,
            box=box.ROUNDED,
            border_style="cyan",
            padding=(1, 2)
        )
    
    async def render_deals_table(self) -> Table:
        """Render the deals table showing all deals (thread-safe)."""
        # Create a snapshot of deals with lock
        async with self.lock:
            deals_snapshot = [dict(d) if d else None for d in self.all_deals]
            total_count = self.deals_created
            expected_count = self.total_expected_deals
        
        table = Table(
            title=f"Deals Processing Status ({total_count}/{expected_count} created)",
            box=box.ROUNDED,
            show_header=True,
            header_style="bold magenta",
            title_style="bold cyan"
        )
        
        table.add_column("#", style="dim", width=3)
        table.add_column("ID", style="dim", width=12)
        table.add_column("Borrower", style="cyan", width=20)
        table.add_column("Amount", justify="right", style="green", width=12)
        table.add_column("Amount Executed", justify="right", style="yellow", width=15)
        table.add_column("Status", justify="center", width=12)
        
        # Always show all slots (empty or filled)
        for idx, deal in enumerate(deals_snapshot, 1):
            if deal is None:
                # Empty slot - waiting for deal
                table.add_row(
                    f"[dim]{idx}[/dim]",
                    "[dim]---[/dim]",
                    "[dim]Waiting...[/dim]",
                    "[dim]$0.00[/dim]",
                    "[dim]$0.00[/dim]",
                    "[dim]---[/dim]"
                )
            else:
                # Filled slot - show deal data
                deal_id = deal.get("id", "")[:10] + ".."
                borrower = deal.get("borrower", "Unknown")[:20]
                deal_amount = deal.get('amount', 0)
                amount = f"${deal_amount:,.2f}"
                status = deal.get("status", "")
                
                # Color code status
                if status == "executed":
                    status_display = "[green]Executed[/green]"
                elif status == "pending":
                    status_display = "[blue]Processing[/blue]"
                else:  # empty string
                    status_display = "[yellow]Pending[/yellow]"
                
                # Get amount executed from the last trade's progress info
                trades = deal.get("trades", [])
                
                if trades and len(trades) > 0:
                    last_trade = trades[-1]
                    amount_so_far = last_trade.get("amount_traded_so_far")
                    
                    if amount_so_far is not None:
                        # Show amount executed with color based on completion
                        percentage = (amount_so_far / deal_amount * 100) if deal_amount > 0 else 0
                        
                        if percentage >= 100:
                            # Fully executed
                            amount_exec_display = f"[green]${amount_so_far:,.2f}[/green]"
                        elif percentage > 0:
                            # Partially executed
                            amount_exec_display = f"[yellow]${amount_so_far:,.2f}[/yellow]"
                        else:
                            # Not started
                            amount_exec_display = "[dim]$0.00[/dim]"
                    else:
                        amount_exec_display = "[dim]$0.00[/dim]"
                else:
                    amount_exec_display = "[dim]$0.00[/dim]"
                
                table.add_row(f"{idx}", deal_id, borrower, amount, amount_exec_display, status_display)
        
        return table
    
    async def render_statistics(self) -> Panel:
        """Render statistics panel (thread-safe)."""
        # Create snapshot with lock
        async with self.lock:
            deals_snapshot = [dict(d) if d else None for d in self.all_deals]
            total_deals = self.deals_created
            expected_deals = self.total_expected_deals
        
        # Filter out None values for calculations
        valid_deals = [d for d in deals_snapshot if d is not None]
        executed = sum(1 for d in valid_deals if d.get("status") == "executed")
        processing = sum(1 for d in valid_deals if d.get("status") == "pending")
        pending = sum(1 for d in valid_deals if d.get("status") == "")
        total_trades = sum(len(d.get("trades", [])) for d in valid_deals)
        
        # Calculate total amounts
        total_amount = sum(d.get("amount", 0) for d in valid_deals)
        
        # Calculate total executed amount from latest trade progress
        total_executed_amount = 0
        for deal in valid_deals:
            trades = deal.get("trades", [])
            if trades and len(trades) > 0:
                last_trade = trades[-1]
                amount_so_far = last_trade.get("amount_traded_so_far")
                if amount_so_far is not None:
                    total_executed_amount += amount_so_far
        
        # Calculate execution rate
        execution_rate = (total_executed_amount / total_amount * 100) if total_amount > 0 else 0
        
        # Trade subscription status
        trade_sub_status = "Active" if self.trade_subscription_active else "Inactive"
        trade_sub_color = "green" if self.trade_subscription_active else "red"
        
        stats_text = (
            f"[cyan]Deals Created:[/cyan]      {total_deals}/{expected_deals}\n"
            f"[green]Executed:[/green]          {executed}\n"
            f"[blue]Processing:[/blue]         {processing}\n"
            f"[yellow]Pending:[/yellow]           {pending}\n"
            f"[magenta]Total Trades:[/magenta]      {total_trades} (rcvd: {self.trades_received})\n"
            f"[cyan]Total Amount:[/cyan]       ${total_amount:,.2f}\n"
            f"[green]Total Executed:[/green]    ${total_executed_amount:,.2f}\n"
            f"[yellow]Execution Rate:[/yellow]    {execution_rate:.1f}%\n"
            f"[{trade_sub_color}]Trade Sub:[/{trade_sub_color}]        {trade_sub_status}"
        )
        
        return Panel(
            stats_text,
            title="[bold]Statistics[/bold]",
            border_style="cyan",
            box=box.ROUNDED
        )
    
    async def create_layout(self) -> Layout:
        """Create the overall layout (async for thread-safe rendering)."""
        layout = Layout()
        
        layout.split_column(
            Layout(name="header", size=7),
            Layout(name="statistics", size=13),
            Layout(name="table", ratio=1)
        )
        
        layout["header"].update(self.render_header())
        layout["statistics"].update(await self.render_statistics())
        layout["table"].update(await self.render_deals_table())
        
        return layout
    
    async def create_deals(self, count: int) -> List[Dict[str, Any]]:
        """Create deals via GraphQL mutation."""
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT) as client:
                query = """
                    mutation CreateDeals($count: Int!) {
                        createDeals(count: $count) {
                            id
                            amount
                            borrower
                            status
                            interestRate
                            termMonths
                            createdAt
                        }
                    }
                """
                
                response = await client.post(
                    GRAPHQL_URL,
                    json={"query": query, "variables": {"count": count}},
                    headers={"Content-Type": "application/json"}
                )
                
                if response.status_code == 200:
                    data = response.json()
                    if data.get("data") and "createDeals" in data["data"]:
                        return data["data"]["createDeals"]
            return []
        except Exception as e:
            console.print(f"[red]Error creating deals: {e}[/red]")
            return []
    
    async def stop_trading_service(self) -> bool:
        """Stop the trading service."""
        try:
            cmd = self.docker_cmd.split() + ["stop", "trading-svc"]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            return result.returncode == 0
        except Exception:
            return False
    
    async def start_trading_service(self) -> bool:
        """Start the trading service."""
        try:
            cmd = self.docker_cmd.split() + ["start", "trading-svc"]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            return result.returncode == 0
        except Exception:
            return False
    
    async def wait_for_service_health(self, max_wait: int = 30) -> bool:
        """Wait for trading service to become healthy."""
        for attempt in range(max_wait):
            try:
                async with httpx.AsyncClient(timeout=2.0) as client:
                    response = await client.get(TRADING_HEALTH_URL)
                    if response.status_code == 200:
                        return True
            except Exception:
                pass
            await asyncio.sleep(1)
        return False


async def subscribe_to_deals(demo: RealtimeDemo) -> None:
    """Background task that subscribes to deal updates via WebSocket."""
    try:
        transport = WebsocketsTransport(url=GRAPHQL_WS_URL)
        
        async with Client(
            transport=transport,
            fetch_schema_from_transport=False,
        ) as session:
            subscription = gql("""
                subscription {
                    dealUpdates {
                        eventType
                        deal {
                            id
                            amount
                            borrower
                            status
                            interestRate
                            termMonths
                            createdAt
                        }
                    }
                }
            """)
            
            demo.subscription_active = True
            
            async for result in session.subscribe(subscription):
                if not demo.running:
                    break
                
                event = result.get("dealUpdates")
                if event:
                    event_type = event.get("eventType", "")
                    deal_data = event.get("deal", {})
                    
                    deal_dict = {
                        "id": deal_data.get("id", ""),
                        "amount": deal_data.get("amount", 0.0),
                        "borrower": deal_data.get("borrower", ""),
                        "status": deal_data.get("status", ""),
                        "interest_rate": deal_data.get("interestRate", 0.0),
                        "term_months": deal_data.get("termMonths", 0),
                        "created_at": deal_data.get("createdAt", ""),
                    }
                    
                    await demo.update_deal_from_event(event_type, deal_dict)
    
    except Exception as e:
        console.print(f"[yellow]Deal subscription error: {e}[/yellow]")
        demo.subscription_active = False


async def sync_trades_after_reconnect(demo: RealtimeDemo) -> None:
    """Query and sync all trades after reconnecting."""
    try:
        query = gql("""
            query {
                deals {
                    id
                    trades {
                        id
                        dealId
                        amount
                        price
                        side
                        status
                        createdAt
                        updatedAt
                        amountTradedSoFar
                        totalDealAmount
                        tradeIndex
                        totalTradesCount
                    }
                }
            }
        """)
        
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                GRAPHQL_URL,
                json={"query": str(query)},
                headers={"Content-Type": "application/json"}
            )
            
            if response.status_code == 200:
                data = response.json()
                deals_data = data.get("data", {}).get("deals", [])
                
                async with demo.lock:
                    for deal_data in deals_data:
                        deal_id = deal_data.get("id")
                        trades_data = deal_data.get("trades", [])
                        
                        for deal in demo.all_deals:
                            if deal and deal.get("id") == deal_id:
                                synced_trades = []
                                for t in trades_data:
                                    synced_trades.append({
                                        "id": t.get("id", ""),
                                        "deal_id": t.get("dealId", ""),
                                        "amount": t.get("amount", 0.0),
                                        "price": t.get("price", 0.0),
                                        "side": t.get("side", ""),
                                        "status": t.get("status", ""),
                                        "created_at": t.get("createdAt", ""),
                                        "updated_at": t.get("updatedAt", ""),
                                        "amount_traded_so_far": t.get("amountTradedSoFar"),
                                        "total_deal_amount": t.get("totalDealAmount"),
                                        "trade_index": t.get("tradeIndex"),
                                        "total_trades_count": t.get("totalTradesCount"),
                                    })
                                
                                deal["trades"] = synced_trades
                                break
    
    except Exception as e:
        pass


async def subscribe_to_trades(demo: RealtimeDemo) -> None:
    """Background task that subscribes to trade updates via WebSocket."""
    retry_delay = 5
    first_connection = True
    
    while demo.running:
        try:
            transport = WebsocketsTransport(url=GRAPHQL_WS_URL)
            
            async with Client(
                transport=transport,
                fetch_schema_from_transport=False,
            ) as session:
                # Sync missed trades on reconnection
                if not first_connection:
                    await sync_trades_after_reconnect(demo)
                first_connection = False
                
                subscription = gql("""
                    subscription {
                        tradeUpdates {
                            eventType
                            trade {
                                id
                                dealId
                                amount
                                price
                                side
                                status
                                createdAt
                                updatedAt
                                amountTradedSoFar
                                totalDealAmount
                                tradeIndex
                                totalTradesCount
                            }
                        }
                    }
                """)
                
                async for result in session.subscribe(subscription):
                    if not demo.running:
                        break
                    
                    event = result.get("tradeUpdates")
                    if event:
                        event_type = event.get("eventType", "")
                        trade_data = event.get("trade", {})
                        
                        trade_dict = {
                            "id": trade_data.get("id", ""),
                            "deal_id": trade_data.get("dealId", ""),
                            "amount": trade_data.get("amount", 0.0),
                            "price": trade_data.get("price", 0.0),
                            "side": trade_data.get("side", ""),
                            "status": trade_data.get("status", ""),
                            "created_at": trade_data.get("createdAt", ""),
                            "updated_at": trade_data.get("updatedAt", ""),
                            "amount_traded_so_far": trade_data.get("amountTradedSoFar"),
                            "total_deal_amount": trade_data.get("totalDealAmount"),
                            "trade_index": trade_data.get("tradeIndex"),
                            "total_trades_count": trade_data.get("totalTradesCount"),
                        }
                        
                        demo.trade_subscription_active = True
                        demo.trades_received += 1
                        
                        deal_id = trade_dict["deal_id"]
                        
                        # Update trades for deal
                        async with demo.lock:
                            for deal in demo.all_deals:
                                if deal and deal.get("id") == deal_id:
                                    if "trades" not in deal:
                                        deal["trades"] = []
                                    
                                    if event_type == "ADD":
                                        deal["trades"].append(trade_dict)
                                    elif event_type == "UPDATE":
                                        for i, trade in enumerate(deal["trades"]):
                                            if trade.get("id") == trade_dict["id"]:
                                                deal["trades"][i] = trade_dict
                                                break
                                    elif event_type == "DELETE":
                                        deal["trades"] = [t for t in deal["trades"] if t.get("id") != trade_dict["id"]]
                                    break
        
        except Exception as e:
            demo.trade_subscription_active = False
            
            if demo.running:
                await asyncio.sleep(retry_delay)
            else:
                break


async def check_docker_compose_command() -> str:
    """Check which docker compose command is available."""
    try:
        result = subprocess.run(
            ["docker", "compose", "version"],
            capture_output=True,
            text=True,
            timeout=5
        )
        if result.returncode == 0:
            return "docker compose"
    except Exception:
        pass
    
    try:
        result = subprocess.run(
            ["docker-compose", "version"],
            capture_output=True,
            text=True,
            timeout=5
        )
        if result.returncode == 0:
            return "docker-compose"
    except Exception:
        pass
    
    console.print("[red]Docker compose not found![/red]")
    sys.exit(1)


async def check_gateway() -> bool:
    """Check if the gateway is available."""
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            response = await client.post(
                GRAPHQL_URL,
                json={"query": "{ __typename }"},
                headers={"Content-Type": "application/json"}
            )
            if response.status_code == 200:
                data = response.json()
                if "data" in data:
                    return True
    except Exception:
        pass
    
    return False


async def check_service_health(url: str) -> bool:
    """Check if a service is healthy."""
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(url)
            if response.status_code == 200:
                return True
    except Exception:
        pass
    
    return False


async def check_origination_status() -> None:
    """Warn if auto-origination might be enabled."""
    console.print("[bold]Checking origination service status...[/bold]")
    console.print("[yellow]Note:[/yellow] For accurate demo results:")
    console.print("  - Set ORIGINATION_ENABLED=false in docker-compose.yml")
    console.print("  - Restart deals-svc: docker-compose restart deals-svc")
    console.print()


async def cleanup_database(docker_cmd: str) -> bool:
    """Clean up database and Redis before starting demo."""
    console.print("[bold]Cleaning up database and Redis...[/bold]")
    
    try:
        # Clean MongoDB
        result = subprocess.run(
            [
                "docker", "exec", "microservices-arc-mongodb-1",
                "mongosh", "microservice_db", "--quiet", "--eval",
                "db.deals.deleteMany({}); db.trades.deleteMany({}); db.consumer_offsets.deleteMany({}); print('Cleared MongoDB')"
            ],
            capture_output=True,
            text=True,
            timeout=10
        )
        if result.returncode == 0:
            console.print("[green]✓[/green] MongoDB cleared")
        
        # Clean Redis
        result = subprocess.run(
            ["docker", "exec", "microservices-arc-redis-1", "redis-cli", "FLUSHALL"],
            capture_output=True,
            text=True,
            timeout=10
        )
        if result.returncode == 0:
            console.print("[green]✓[/green] Redis cleared")
        
        # Restart services
        console.print("[dim]Restarting services...[/dim]")
        cmd = docker_cmd.split() + ["restart", "trading-svc", "deals-svc"]
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=30
        )
        if result.returncode == 0:
            console.print("[green]✓[/green] Services restarted")
            await asyncio.sleep(5)
        
        console.print()
        console.print("[bold green]✓ Database cleanup complete![/bold green]")
        console.print()
        return True
    except Exception as e:
        console.print(f"[red]✗[/red] Error during cleanup: {e}")
        console.print("[yellow]⚠[/yellow] Continuing anyway...")
        console.print()
        return False


async def run_demo():
    """Run the real-time demo."""
    demo = RealtimeDemo()
    
    # Pre-flight checks
    console.print("[bold cyan]Real-time Microservices Resilience Demo[/bold cyan]\n")
    console.print("[dim]Running pre-flight checks...[/dim]")
    
    if not await check_gateway():
        console.print("[red]Gateway is not available. Please start it first.[/red]")
        sys.exit(1)
    
    if not await check_service_health(DEALS_HEALTH_URL):
        console.print("[red]Deals service is not available.[/red]")
        sys.exit(1)
    
    if not await check_service_health(TRADING_HEALTH_URL):
        console.print("[red]Trading service is not available.[/red]")
        sys.exit(1)
    
    demo.docker_cmd = await check_docker_compose_command()
    
    console.print("[green]✓ All pre-flight checks passed![/green]")
    console.print()
    
    # Check origination status and warn user
    await check_origination_status()
    
    # Clean up database
    await cleanup_database(demo.docker_cmd)
    
    console.print("[dim]Starting real-time demo with WebSocket subscriptions...[/dim]\n")
    await asyncio.sleep(2)
    
    # Start subscription tasks
    deal_subscription_task = asyncio.create_task(subscribe_to_deals(demo))
    trade_subscription_task = asyncio.create_task(subscribe_to_trades(demo))
    
    # Wait for subscriptions to connect
    await asyncio.sleep(2)
    
    # Start the live display
    with Live(await demo.create_layout(), refresh_per_second=2, console=console) as live:
        
        # Phase 1: Baseline
        demo.current_phase = "PHASE 1: BASELINE OPERATION"
        demo.phase_details = "Creating 5 deals with trading service online"
        demo.trading_service_status = "online"
        live.update(await demo.create_layout())
        
        await asyncio.sleep(2)
        
        demo.phase_details = "Creating 5 deals..."
        live.update(await demo.create_layout())
        
        created = await demo.create_deals(5)
        created_count = len(created)
        
        demo.phase_details = f"Created {created_count} deals, waiting for processing..."
        live.update(await demo.create_layout())
        
        # Wait for processing
        start_time = time.time()
        while time.time() - start_time < 60:
            live.update(await demo.create_layout())
            
            async with demo.lock:
                fully_executed = 0
                for d in demo.all_deals:
                    if d and d.get("status") == "executed":
                        trades = d.get("trades", [])
                        if trades:
                            last_trade = trades[-1]
                            amount_so_far = last_trade.get("amount_traded_so_far", 0)
                            deal_amount = d.get("amount", 0)
                            if abs(amount_so_far - deal_amount) < 0.01:
                                fully_executed += 1
            
            if fully_executed >= created_count:
                break
            
            await asyncio.sleep(1)
        
        demo.phase_details = "Phase 1 complete - all deals processed!"
        live.update(await demo.create_layout())
        await asyncio.sleep(3)
        
        # Phase 2: Downtime
        demo.current_phase = "PHASE 2: RESILIENCE TEST - DOWNTIME"
        demo.phase_details = "Stopping trading service..."
        demo.trading_service_status = "offline"
        live.update(await demo.create_layout())
        
        await demo.stop_trading_service()
        await asyncio.sleep(2)
        
        demo.phase_details = "Trading service OFFLINE - creating 5 deals..."
        live.update(await demo.create_layout())
        
        created = await demo.create_deals(5)
        created_count_phase2 = len(created)
        
        demo.phase_details = f"Created {created_count_phase2} deals while service was down!"
        live.update(await demo.create_layout())
        
        # Wait to show deals not processing
        for _ in range(10):
            live.update(await demo.create_layout())
            await asyncio.sleep(2)
        
        demo.phase_details = "Phase 2 complete - deals queued for processing"
        live.update(await demo.create_layout())
        await asyncio.sleep(3)
        
        # Phase 3: Recovery
        demo.current_phase = "PHASE 3: RECOVERY & EVENT REPLAY"
        demo.phase_details = "Starting trading service..."
        demo.trading_service_status = "recovering"
        live.update(await demo.create_layout())
        
        await demo.start_trading_service()
        await demo.wait_for_service_health(30)
        
        # Sync trades processed during downtime
        console.print("[bold]Syncing trades processed during downtime...[/bold]")
        await sync_trades_after_reconnect(demo)
        live.update(await demo.create_layout())
        
        demo.phase_details = "Trading service back online - creating 5 more deals..."
        demo.trading_service_status = "online"
        live.update(await demo.create_layout())
        
        await asyncio.sleep(2)
        
        created = await demo.create_deals(5)
        created_count_phase3 = len(created)
        
        demo.phase_details = f"Created {created_count_phase3} deals - waiting for backlog processing..."
        live.update(await demo.create_layout())
        
        # Wait for all deals to process
        start_time = time.time()
        
        while time.time() - start_time < 300:
            async with demo.lock:
                target_deals = demo.deals_created
                executed = sum(1 for d in demo.all_deals if d and d.get("status") == "executed")
                
                fully_executed = 0
                for deal in demo.all_deals:
                    if deal is None:
                        continue
                    deal_amount = deal.get("amount", 0)
                    trades = deal.get("trades", [])
                    if trades:
                        last_trade = trades[-1]
                        amount_so_far = last_trade.get("amount_traded_so_far", 0)
                        if amount_so_far and abs(amount_so_far - deal_amount) < 1.0:
                            fully_executed += 1
            
            demo.phase_details = f"Processing: {executed}/{target_deals} status=executed, {fully_executed}/{target_deals} amount matched..."
            live.update(await demo.create_layout())
            
            if fully_executed >= target_deals:
                break
            
            await asyncio.sleep(1)
        
        # Final verification
        demo.current_phase = "PHASE 4: VERIFICATION COMPLETE"
        async with demo.lock:
            target_deals = demo.deals_created
            valid_deals = [d for d in demo.all_deals if d is not None]
            executed = sum(1 for d in valid_deals if d.get("status") == "executed")
            
            fully_executed = 0
            for deal in valid_deals:
                deal_amount = deal.get("amount", 0)
                trades = deal.get("trades", [])
                if trades:
                    last_trade = trades[-1]
                    amount_so_far = last_trade.get("amount_traded_so_far", 0)
                    if amount_so_far and abs(amount_so_far - deal_amount) < 1.0:
                        fully_executed += 1
        
        if fully_executed == target_deals:
            demo.phase_details = f"✓ SUCCESS: All {target_deals} deals fully executed! Zero data loss demonstrated."
        else:
            demo.phase_details = f"⚠ {fully_executed}/{target_deals} deals fully executed (status: {executed} executed)"
        
        live.update(await demo.create_layout())
        
        # Keep display for 10 seconds
        await asyncio.sleep(10)
    
    # Cleanup
    demo.running = False
    deal_subscription_task.cancel()
    trade_subscription_task.cancel()
    try:
        await deal_subscription_task
    except asyncio.CancelledError:
        pass
    try:
        await trade_subscription_task
    except asyncio.CancelledError:
        pass


async def main():
    """Main entry point."""
    try:
        await run_demo()
    except KeyboardInterrupt:
        console.print("\n[yellow]Demo interrupted by user[/yellow]")
        sys.exit(1)
    except Exception as e:
        console.print(f"\n[red]Demo failed with error: {e}[/red]")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
