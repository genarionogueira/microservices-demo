#!/usr/bin/env python3
"""
Resilience Demo Script - Microservices Architecture

This demo showcases the resilience of the microservices architecture by demonstrating
that no deals are lost when the trading service goes down and recovers.

Demo Flow:
    Phase 1: Baseline (5 deals) - Normal operation
    Phase 2: Downtime (5 deals) - Trading service offline
    Phase 3: Recovery (5 deals) - Service comes back, processes backlog
    Phase 4: Verification - Prove zero data loss

Key Features:
    - Visual tables showing real-time processing status
    - Service health indicators
    - Narration explaining each phase
    - Comprehensive statistics and summary

Requirements:
    - ORIGINATION_ENABLED=false in docker-compose.yml
      (Prevents background auto-generation of deals during demo)
    - All services running (gateway, deals-svc, trading-svc)
    - MongoDB and Redis available

Run with: poetry run python scripts/full_demo.py
"""

import asyncio
import sys
import subprocess
import time
from typing import Dict, List, Optional, Any, Tuple
from datetime import datetime

# Rich library for beautiful console output
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TaskProgressColumn
from rich.layout import Layout
from rich.live import Live
from rich import box
from rich.text import Text

# GraphQL client
import httpx
from gql import Client, gql
from gql.transport.aiohttp import AIOHTTPTransport

# Configuration
GATEWAY_URL = "http://localhost:4000"
GRAPHQL_URL = f"{GATEWAY_URL}/graphql"
DEALS_HEALTH_URL = "http://localhost:8000/health"
TRADING_HEALTH_URL = "http://localhost:8001/health"
TIMEOUT = 60.0

# Global console
console = Console()

# Service status tracking
class ServiceStatus:
    ONLINE = "🟢"
    OFFLINE = "🔴"
    RECOVERING = "🟡"

# Processing status
class ProcessingStatus:
    PROCESSED = "✓"
    PENDING = "⏳"
    PROCESSING = "🔄"
    ERROR = "❌"


def print_banner(title: str, subtitle: str = "") -> None:
    """Print a beautiful banner."""
    console.print()
    panel = Panel(
        f"[bold cyan]{title}[/bold cyan]\n[dim]{subtitle}[/dim]",
        box=box.DOUBLE,
        border_style="cyan",
        padding=(1, 2)
    )
    console.print(panel)
    console.print()


def print_narrator(message: str, style: str = "bold yellow") -> None:
    """Print a narrator message."""
    console.print()
    panel = Panel(
        f"[{style}]{message}[/{style}]",
        box=box.ROUNDED,
        border_style="yellow",
        title="[bold]📢 Narrator[/bold]",
        title_align="left"
    )
    console.print(panel)
    console.print()


def create_service_status_panel(deals: str, gateway: str, trading: str) -> Panel:
    """Create a service status panel."""
    status_text = (
        f"Gateway:        {gateway} Online\n"
        f"Deals Service:  {deals} Online\n"
        f"Trading Service: {trading} {'Online' if trading == ServiceStatus.ONLINE else 'Offline' if trading == ServiceStatus.OFFLINE else 'Recovering'}"
    )
    return Panel(
        status_text,
        title="[bold]Service Status[/bold]",
        border_style="green" if trading == ServiceStatus.ONLINE else "red" if trading == ServiceStatus.OFFLINE else "yellow",
        box=box.ROUNDED
    )


def create_statistics_panel(deals_created: int, total_deals: int, trades_generated: int, deals_pending: int) -> Panel:
    """Create a statistics panel."""
    deals_processed = deals_created - deals_pending
    stats_text = (
        f"Deals Created:    {deals_created}/{total_deals}\n"
        f"Deals Processed:  {deals_processed}\n"
        f"Deals Pending:    {deals_pending}\n"
        f"Trades Generated: {trades_generated}"
    )
    return Panel(
        stats_text,
        title="[bold]Statistics[/bold]",
        border_style="cyan",
        box=box.ROUNDED
    )


def create_deals_table(deals: List[Dict[str, Any]], show_trades: bool = True, show_progress: bool = False) -> Table:
    """Create a table showing deals and their processing status.
    
    Args:
        deals: List of deal dictionaries
        show_trades: Whether to show trade count column
        show_progress: Whether to show detailed progress information (requires progress fields in trades)
    """
    table = Table(title="Deals Status", box=box.ROUNDED, show_header=True, header_style="bold magenta")
    
    table.add_column("ID", style="dim", width=12)
    table.add_column("Amount", justify="right", style="green")
    table.add_column("Borrower", style="cyan", width=20)
    table.add_column("Status", style="yellow")
    if show_trades:
        table.add_column("Trades", justify="center")
        if show_progress:
            table.add_column("Progress", style="cyan", width=20)
        table.add_column("Processing", justify="center")
    
    for deal in deals[-10:]:  # Show last 10 deals
        deal_id = deal.get("id", "")[:8] + "..."
        amount = f"${deal.get('amount', 0):,.2f}"
        borrower = deal.get("borrower", "Unknown")[:20]
        status = deal.get("status", "unknown")
        
        if show_trades:
            trades = deal.get("trades", [])
            trade_count = len(trades) if trades else 0
            
            if trade_count > 0:
                processing = f"[green]{ProcessingStatus.PROCESSED}[/green]"
                trade_str = f"[green]{trade_count}[/green]"
                
                # Calculate progress from trade data
                if show_progress:
                    if trades:
                        # Use the last trade's progress info (most complete)
                        last_trade = trades[-1]
                        # Check if progress fields exist and are not None
                        if (last_trade.get("totalTradesCount") is not None and 
                            last_trade.get("amountTradedSoFar") is not None):
                            trade_idx = last_trade.get("tradeIndex") or trade_count
                            total_count = last_trade.get("totalTradesCount") or trade_count
                            amount_so_far = last_trade.get("amountTradedSoFar") or 0
                            deal_amount = last_trade.get("totalDealAmount") or deal.get("amount", 0)
                            progress_str = f"{trade_idx}/{total_count} | ${amount_so_far:,.0f}/${deal_amount:,.0f}"
                        else:
                            # Fallback if progress fields not available
                            progress_str = f"{trade_count} trades"
                    else:
                        progress_str = "[dim]waiting...[/dim]"
                else:
                    progress_str = ""
            else:
                processing = f"[yellow]{ProcessingStatus.PENDING}[/yellow]"
                trade_str = "[dim]0[/dim]"
                if show_progress:
                    progress_str = "[dim]waiting...[/dim]"
                else:
                    progress_str = ""
            
            if show_progress:
                table.add_row(deal_id, amount, borrower, status, trade_str, progress_str, processing)
            else:
                table.add_row(deal_id, amount, borrower, status, trade_str, processing)
        else:
            table.add_row(deal_id, amount, borrower, status)
    
    return table


async def check_docker_compose_command() -> str:
    """Check which docker compose command is available."""
    print_narrator("Checking docker compose compatibility...")
    
    # Try 'docker compose' (new style)
    try:
        result = subprocess.run(
            ["docker", "compose", "version"],
            capture_output=True,
            text=True,
            timeout=5
        )
        if result.returncode == 0:
            console.print("[green]✓[/green] Using 'docker compose' (new style)")
            return "docker compose"
    except Exception:
        pass
    
    # Try 'docker-compose' (old style)
    try:
        result = subprocess.run(
            ["docker-compose", "version"],
            capture_output=True,
            text=True,
            timeout=5
        )
        if result.returncode == 0:
            console.print("[green]✓[/green] Using 'docker-compose' (old style)")
            return "docker-compose"
    except Exception:
        pass
    
    console.print("[red]✗[/red] Docker compose not found!")
    sys.exit(1)


async def check_gateway() -> bool:
    """Check if the gateway is available."""
    console.print("[dim]Checking gateway availability...[/dim]")
    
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
                    console.print("[green]✓[/green] Gateway is available")
                    return True
    except Exception as e:
        console.print(f"[red]✗[/red] Gateway is not available: {e}")
        console.print("[yellow]Make sure the gateway is running: docker-compose up gateway[/yellow]")
        return False
    
    return False


async def check_service_health(url: str, service_name: str) -> bool:
    """Check if a service is healthy."""
    console.print(f"[dim]Checking {service_name} health...[/dim]")
    
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(url)
            if response.status_code == 200:
                console.print(f"[green]✓[/green] {service_name} is healthy")
                return True
    except Exception as e:
        console.print(f"[red]✗[/red] {service_name} is not healthy: {e}")
        return False
    
    return False


async def create_deals(count: int) -> List[Dict[str, Any]]:
    """Create deals via GraphQL mutation."""
    try:
        transport = AIOHTTPTransport(url=GRAPHQL_URL)
        async with Client(
            transport=transport,
            fetch_schema_from_transport=False,
            execute_timeout=TIMEOUT
        ) as session:
            mutation = gql("""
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
            """)
            
            result = await session.execute(mutation, variable_values={"count": count})
            
            if result and "createDeals" in result:
                return result["createDeals"]
            else:
                console.print("[red]✗[/red] Failed to create deals")
                return []
    except Exception as e:
        console.print(f"[red]✗[/red] Error creating deals: {e}")
        return []


async def query_deals_with_trades() -> List[Dict[str, Any]]:
    """Query all deals with federated trades field."""
    try:
        transport = AIOHTTPTransport(url=GRAPHQL_URL)
        async with Client(
            transport=transport,
            fetch_schema_from_transport=False,
            execute_timeout=TIMEOUT
        ) as session:
            query = gql("""
                query GetDealsWithTrades {
                    deals {
                        id
                        amount
                        borrower
                        status
                        trades {
                            id
                            dealId
                            amount
                            status
                            amountTradedSoFar
                            totalDealAmount
                            tradeIndex
                            totalTradesCount
                        }
                    }
                }
            """)
            
            result = await session.execute(query)
            
            if result and "deals" in result:
                return result["deals"]
            else:
                return []
    except Exception as e:
        console.print(f"[yellow]⚠[/yellow] Federation query failed: {e}")
        return []


async def query_deals_without_trades() -> List[Dict[str, Any]]:
    """Query deals without trades field (for when federation is down)."""
    try:
        transport = AIOHTTPTransport(url=GRAPHQL_URL)
        async with Client(
            transport=transport,
            fetch_schema_from_transport=False,
            execute_timeout=TIMEOUT
        ) as session:
            query = gql("""
                query GetDeals {
                    deals {
                        id
                        amount
                        borrower
                        status
                    }
                }
            """)
            
            result = await session.execute(query)
            
            if result and "deals" in result:
                return result["deals"]
            else:
                return []
    except Exception as e:
        console.print(f"[red]✗[/red] Query failed: {e}")
        return []


async def get_deal_statistics() -> Dict[str, int]:
    """Query deals and count by status.
    
    Returns:
        Dictionary with counts:
        {
            "total": 30,
            "executed": 15,
            "pending": 10,
            "empty": 5
        }
    """
    try:
        transport = AIOHTTPTransport(url=GRAPHQL_URL)
        async with Client(
            transport=transport,
            fetch_schema_from_transport=False,
            execute_timeout=TIMEOUT
        ) as session:
            query = gql("""
                query GetDealStats {
                    deals {
                        id
                        status
                    }
                }
            """)
            
            result = await session.execute(query)
            
            if result and "deals" in result:
                deals = result["deals"]
                stats = {
                    "total": len(deals),
                    "executed": sum(1 for d in deals if d.get("status") == "executed"),
                    "pending": sum(1 for d in deals if d.get("status") == "pending"),
                    "empty": sum(1 for d in deals if d.get("status") == ""),
                }
                return stats
            else:
                return {"total": 0, "executed": 0, "pending": 0, "empty": 0}
    except Exception as e:
        console.print(f"[red]✗[/red] Failed to get deal statistics: {e}")
        return {"total": 0, "executed": 0, "pending": 0, "empty": 0}


async def verify_database_empty(max_retries: int = 3, retry_delay: int = 2) -> bool:
    """Verify database is completely empty.
    
    Polls the database to ensure no deals exist. This is critical after cleanup
    to ensure we start with a clean slate and avoid ghost deals.
    
    Args:
        max_retries: Number of times to check (default 3)
        retry_delay: Seconds to wait between retries (default 2)
    
    Returns:
        True if database is empty, False otherwise
    """
    for attempt in range(max_retries):
        stats = await get_deal_statistics()
        if stats['total'] == 0:
            console.print("[green]✓[/green] Database verified empty")
            return True
        
        if attempt < max_retries - 1:
            console.print(
                f"[yellow]⚠[/yellow] Database not empty ({stats['total']} deals found), "
                f"retry {attempt + 1}/{max_retries - 1}"
            )
            await asyncio.sleep(retry_delay)
    
    # Final check failed
    stats = await get_deal_statistics()
    console.print(f"[red]✗[/red] Database still has {stats['total']} deals after {max_retries} attempts")
    return False


async def wait_for_deals_processed(
    deal_ids: List[str],
    max_wait: int = 300,
    poll_interval: int = 2
) -> Tuple[int, int]:
    """Poll until all specified deals have status='executed'.
    
    Shows real-time progress with counts and processing rate.
    NOW TRACKS SPECIFIC DEALS BY ID TO AVOID COUNTING GHOST DEALS.
    
    Args:
        deal_ids: List of deal IDs to track (only our created deals)
        max_wait: Maximum time to wait in seconds (default 5 minutes)
        poll_interval: How often to poll in seconds (default 2s)
    
    Returns:
        Tuple of (executed_count, total_deals_tracked)
    """
    start_time = time.time()
    last_executed = 0
    target_count = len(deal_ids)
    deal_id_set = set(deal_ids)  # For fast lookup
    
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        TextColumn("[cyan]{task.fields[status]}[/cyan]"),
        console=console
    ) as progress:
        task = progress.add_task(
            f"[cyan]Waiting for {target_count} deals to process...",
            total=target_count,
            status=""
        )
        
        while time.time() - start_time < max_wait:
            # Query all deals with trades to get status
            all_deals = await query_deals_with_trades()
            
            # CRITICAL: Filter to only our deals
            our_deals = [d for d in all_deals if d.get("id") in deal_id_set]
            
            # Count executed from our deals only (by status)
            executed = sum(1 for d in our_deals if d.get("status") == "executed")
            pending = sum(1 for d in our_deals if d.get("status") == "pending")
            total = len(our_deals)
            
            # Calculate processing rate
            elapsed = time.time() - start_time
            if elapsed > 0 and executed > last_executed:
                rate = (executed - last_executed) / (elapsed if last_executed == 0 else poll_interval)
                rate_str = f"{rate:.1f} deals/sec"
            else:
                rate_str = "calculating..."
            
            # Update progress
            progress.update(
                task,
                completed=min(executed, target_count),
                status=f"[{executed}/{target_count}] pending: {pending}, rate: {rate_str}"
            )
            
            last_executed = executed
            
            # Check if ALL our deals are executed
            if executed >= target_count:
                elapsed = time.time() - start_time
                console.print(f"[green]✓[/green] {executed} deals executed in {elapsed:.1f}s")
                return executed, total
            
            await asyncio.sleep(poll_interval)
        
        # Timeout reached
        all_deals = await query_deals_with_trades()
        our_deals = [d for d in all_deals if d.get("id") in deal_id_set]
        executed = sum(1 for d in our_deals if d.get("status") == "executed")
        elapsed = time.time() - start_time
        console.print(f"[yellow]⚠[/yellow] Timeout after {elapsed:.0f}s: {executed}/{target_count} deals executed")
        return executed, len(our_deals)


async def wait_for_federation(max_wait: int = 60, poll_interval: int = 5) -> bool:
    """
    Poll gateway until federation is working.
    Returns True if federation is working, False if timeout.
    """
    console.print(f"[dim]Polling gateway for federation (max {max_wait}s)...[/dim]")
    
    start_time = time.time()
    attempt = 0
    
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        console=console
    ) as progress:
        task = progress.add_task(
            "[cyan]Waiting for gateway to detect service...",
            total=max_wait // poll_interval
        )
        
        while time.time() - start_time < max_wait:
            attempt += 1
            
            try:
                transport = AIOHTTPTransport(url=GRAPHQL_URL)
                async with Client(
                    transport=transport,
                    fetch_schema_from_transport=False,
                    execute_timeout=10.0
                ) as session:
                    # Try a simple federated query
                    query = gql("""
                        query TestFederation {
                            deals {
                                id
                                trades {
                                    id
                                }
                            }
                        }
                    """)
                    
                    result = await session.execute(query)
                    
                    if result and "deals" in result:
                        progress.update(task, completed=max_wait // poll_interval)
                        console.print(f"[green]✓[/green] Federation working after {int(time.time() - start_time)}s")
                        return True
            except Exception:
                pass
            
            progress.update(task, advance=1)
            await asyncio.sleep(poll_interval)
        
        console.print(f"[yellow]⚠[/yellow] Federation not available after {max_wait}s")
        return False


async def stop_trading_service(docker_cmd: str) -> bool:
    """Stop the trading service."""
    console.print("[dim]Stopping trading service...[/dim]")
    
    try:
        cmd = docker_cmd.split() + ["stop", "trading-svc"]
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=30
        )
        if result.returncode == 0:
            console.print("[green]✓[/green] Trading service stopped")
            return True
        else:
            console.print(f"[red]✗[/red] Failed to stop trading service: {result.stderr}")
            return False
    except Exception as e:
        console.print(f"[red]✗[/red] Error stopping trading service: {e}")
        return False


async def start_trading_service(docker_cmd: str) -> bool:
    """Start the trading service."""
    console.print("[dim]Starting trading service...[/dim]")
    
    try:
        cmd = docker_cmd.split() + ["start", "trading-svc"]
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=30
        )
        if result.returncode == 0:
            console.print("[green]✓[/green] Trading service started")
            return True
        else:
            console.print(f"[red]✗[/red] Failed to start trading service: {result.stderr}")
            return False
    except Exception as e:
        console.print(f"[red]✗[/red] Error starting trading service: {e}")
        return False


async def wait_for_service_health(max_wait: int = 30) -> bool:
    """Wait for trading service to become healthy."""
    console.print("[dim]Waiting for trading service to become healthy...[/dim]")
    
    for attempt in range(max_wait):
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                response = await client.get(TRADING_HEALTH_URL)
                if response.status_code == 200:
                    console.print(f"[green]✓[/green] Trading service healthy after {attempt + 1}s")
                    return True
        except Exception:
            pass
        await asyncio.sleep(1)
    
    console.print(f"[yellow]⚠[/yellow] Trading service did not become healthy within {max_wait}s")
    return False


async def phase_1_baseline(all_deals: List[Dict[str, Any]]) -> int:
    """Phase 1: Baseline operation with 5 deals."""
    print_banner(
        "PHASE 1: BASELINE OPERATION",
        "Creating 5 deals with trading service online"
    )
    
    print_narrator(
        "Starting with normal operation. We'll create 5 deals and verify they are processed correctly.",
        style="bold cyan"
    )
    
    # Create 5 deals
    console.print("[bold]Creating 5 deals...[/bold]")
    start_time = time.time()
    created_deals = await create_deals(5)
    elapsed = time.time() - start_time
    
    if not created_deals:
        console.print("[red]✗[/red] Failed to create deals")
        return 0
    
    console.print(f"[green]✓[/green] Created {len(created_deals)} deals in {elapsed:.1f}s")
    all_deals.extend(created_deals)
    
    # Wait for all deals to be processed
    # With 1-5 trades per deal @ 0.5-1.0s each, 5 deals should complete in ~10-25s
    console.print()
    console.print("[bold]Waiting for trading service to process deals...[/bold]")
    executed_count, total_count = await wait_for_deals_processed([d["id"] for d in created_deals], max_wait=60)
    
    # Query with federation
    console.print("[bold]Querying deals with trades (federation)...[/bold]")
    deals_with_trades = await query_deals_with_trades()
    
    if deals_with_trades:
        # Update all_deals with trades info
        deals_map = {d["id"]: d for d in deals_with_trades}
        for deal in all_deals:
            if deal["id"] in deals_map:
                deal["trades"] = deals_map[deal["id"]].get("trades", [])
        
        # Count processed deals
        processed = sum(1 for d in all_deals if len(d.get("trades", [])) > 0)
        total_trades = sum(len(d.get("trades", [])) for d in all_deals)
        
        console.print(f"[green]✓[/green] {processed}/{len(all_deals)} deals processed")
        console.print(f"[green]✓[/green] {total_trades} trades generated")
        
        # Show table
        console.print()
        console.print(create_deals_table(all_deals))
        console.print()
        
        # Show stats
        pending = len(all_deals) - processed
        console.print(create_statistics_panel(len(all_deals), 15, total_trades, pending))
    
    console.print()
    console.print("[bold green]Phase 1 Complete![/bold green]")
    console.print()
    
    return len(created_deals)


async def phase_2_downtime(all_deals: List[Dict[str, Any]], docker_cmd: str) -> int:
    """Phase 2: Create deals while trading service is down."""
    print_banner(
        "PHASE 2: RESILIENCE TEST - DOWNTIME",
        "Simulating trading service failure"
    )
    
    print_narrator(
        "Now we'll shut down the trading service and create 5 more deals.\n"
        "Watch how the deals continue flowing without any errors!\n"
        "Events are safely stored in the Redis stream for later processing.",
        style="bold yellow"
    )
    
    # Stop trading service
    await stop_trading_service(docker_cmd)
    
    # Wait for system to detect failure
    console.print("[dim]Waiting 2 seconds for system to detect failure...[/dim]")
    await asyncio.sleep(2)
    
    # Show service status
    console.print()
    console.print(create_service_status_panel(
        ServiceStatus.ONLINE,
        ServiceStatus.ONLINE,
        ServiceStatus.OFFLINE
    ))
    console.print()
    
    print_narrator(
        "Trading service is OFFLINE. Creating 5 deals...",
        style="bold red"
    )
    
    # Create 5 deals while service is down
    console.print("[bold]Creating 5 deals (with trading service DOWN)...[/bold]")
    start_time = time.time()
    created_deals = await create_deals(5)
    elapsed = time.time() - start_time
    
    if not created_deals:
        console.print("[red]✗[/red] Failed to create deals")
        return 0
    
    console.print(f"[green]✓[/green] Created {len(created_deals)} deals in {elapsed:.1f}s")
    console.print("[bold green]Deals continue flowing - no requests blocked![/bold green]")
    
    all_deals.extend(created_deals)
    
    # Query deals without trades (federation won't work)
    console.print("[dim]Querying deals (without federation)...[/dim]")
    await asyncio.sleep(1)
    
    # Show table
    console.print()
    console.print(create_deals_table(all_deals))
    console.print()
    
    # Show stats
    processed = sum(1 for d in all_deals if len(d.get("trades", [])) > 0)
    pending = len(all_deals) - processed
    total_trades = sum(len(d.get("trades", [])) for d in all_deals)
    
    console.print(create_statistics_panel(len(all_deals), 30, total_trades, pending))
    console.print()
    
    print_narrator(
        f"Notice: {pending} deals are pending (no trades yet).\n"
        "These deals are safely stored and will be processed when trading service recovers!",
        style="bold yellow"
    )
    
    console.print()
    console.print("[bold yellow]Phase 2 Complete! Trading service still DOWN.[/bold yellow]")
    console.print()
    
    return len(created_deals)


async def phase_3_recovery(all_deals: List[Dict[str, Any]], docker_cmd: str) -> int:
    """Phase 3: Recover trading service and create more deals."""
    print_banner(
        "PHASE 3: RECOVERY & EVENT REPLAY",
        "Bringing trading service back online"
    )
    
    print_narrator(
        "Now we'll bring the trading service back online.\n"
        "Watch it process the backlog of deals created during downtime!\n"
        "This demonstrates event replay with persistent offset tracking.",
        style="bold green"
    )
    
    # Start trading service
    await start_trading_service(docker_cmd)
    
    # Wait for health check
    await wait_for_service_health(30)
    
    # Show service status
    console.print()
    console.print(create_service_status_panel(
        ServiceStatus.ONLINE,
        ServiceStatus.ONLINE,
        ServiceStatus.RECOVERING
    ))
    console.print()
    
    # Wait for gateway to detect service
    print_narrator(
        "Waiting for gateway schema poller to detect trading service...\n"
        "The poller runs every 30 seconds, so this may take up to 40 seconds.",
        style="bold cyan"
    )
    
    federation_ok = await wait_for_federation(max_wait=60, poll_interval=5)
    
    if federation_ok:
        console.print()
        console.print(create_service_status_panel(
            ServiceStatus.ONLINE,
            ServiceStatus.ONLINE,
            ServiceStatus.ONLINE
        ))
        console.print()
    
    print_narrator(
        "Trading service is back online! Creating 5 more deals...",
        style="bold green"
    )
    
    # Create 5 more deals
    console.print("[bold]Creating 5 deals (with trading service ONLINE)...[/bold]")
    start_time = time.time()
    created_deals = await create_deals(5)
    elapsed = time.time() - start_time
    
    if not created_deals:
        console.print("[red]✗[/red] Failed to create deals")
        return 0
    
    console.print(f"[green]✓[/green] Created {len(created_deals)} deals in {elapsed:.1f}s")
    all_deals.extend(created_deals)
    
    # Wait for ALL deals to be processed (including backlog from downtime)
    print_narrator(
        "Waiting for trading service to process entire backlog...\n"
        "This includes all deals created during downtime plus new deals!",
        style="bold cyan"
    )
    
    # With 1-5 trades per deal @ 0.5-1.0s each and concurrent processing,
    # 15 deals should complete in ~25-75s (much faster than sequential)
    console.print()
    console.print(f"[bold]Waiting for all {len(all_deals)} deals to be processed...[/bold]")
    executed_count, total_count = await wait_for_deals_processed([d["id"] for d in all_deals], max_wait=90)
    
    # Query with federation
    console.print("[bold]Querying all deals with trades...[/bold]")
    deals_with_trades = await query_deals_with_trades()
    
    if deals_with_trades:
        # Update all_deals with trades info
        deals_map = {d["id"]: d for d in deals_with_trades}
        for deal in all_deals:
            if deal["id"] in deals_map:
                deal["trades"] = deals_map[deal["id"]].get("trades", [])
        
        processed = sum(1 for d in all_deals if len(d.get("trades", [])) > 0)
        total_trades = sum(len(d.get("trades", [])) for d in all_deals)
        
        console.print(f"[green]✓[/green] {processed}/{len(all_deals)} deals processed")
        console.print(f"[green]✓[/green] {total_trades} trades generated")
        
        # Show table
        console.print()
        console.print(create_deals_table(all_deals))
        console.print()
        
        # Show stats
        pending = len(all_deals) - processed
        console.print(create_statistics_panel(len(all_deals), 15, total_trades, pending))
    
    console.print()
    console.print("[bold green]Phase 3 Complete! Event replay working![/bold green]")
    console.print()
    
    return len(created_deals)


async def phase_4_verification(all_deals: List[Dict[str, Any]]) -> None:
    """Phase 4: Final verification and summary."""
    print_banner(
        "PHASE 4: VERIFICATION & SUMMARY",
        "Proving zero data loss"
    )
    
    print_narrator(
        "Final verification: Let's prove that ALL 15 deals were processed.\n"
        "Zero deals should be lost, even those created during downtime!",
        style="bold magenta"
    )
    
    # Get final deal statistics from database (all deals, including potential ghost deals)
    console.print("[bold]Getting final deal statistics...[/bold]")
    stats = await get_deal_statistics()
    
    console.print(f"[cyan]Database Status (all deals):[/cyan]")
    console.print(f"  Total:    {stats['total']}")
    console.print(f"  Executed: {stats['executed']}")
    console.print(f"  Pending:  {stats['pending']}")
    console.print(f"  Empty:    {stats['empty']}")
    console.print()
    
    # Check for ghost deals from previous runs
    total_deals_created = len(all_deals)
    if stats['total'] > total_deals_created:
        ghost_count = stats['total'] - total_deals_created
        console.print(f"[yellow]⚠ Warning: Found {ghost_count} extra deals in database (ghost deals from previous run)[/yellow]")
        console.print(f"[yellow]  Expected {total_deals_created} deals, found {stats['total']} total[/yellow]")
        console.print()
    
    # Query with federation to get trades info
    console.print("[bold]Querying deals with trades (federation)...[/bold]")
    deals_with_trades = await query_deals_with_trades()
    
    # CRITICAL: Filter to only track deals we created (by ID)
    created_deal_ids = {d["id"] for d in all_deals}
    our_deals_from_db = [d for d in deals_with_trades if d["id"] in created_deal_ids]
    
    # Update all_deals with trades and status info from database
    deals_map = {d["id"]: d for d in our_deals_from_db}
    for deal in all_deals:
        if deal["id"] in deals_map:
            deal["trades"] = deals_map[deal["id"]].get("trades", [])
            deal["status"] = deals_map[deal["id"]].get("status", deal.get("status", ""))
    
    # Calculate final statistics ONLY for our deals
    total_deals = len(all_deals)
    deals_with_trades_count = sum(1 for d in all_deals if len(d.get("trades", [])) > 0)
    deals_without_trades = total_deals - deals_with_trades_count
    total_trades = sum(len(d.get("trades", [])) for d in all_deals)
    
    # Calculate trade distribution (validates 1-5 trades limit)
    trade_counts = {}
    for deal in all_deals:
        count = len(deal.get("trades", []))
        if count > 0:  # Only count deals with trades
            trade_counts[count] = trade_counts.get(count, 0) + 1
    
    avg_trades = total_trades / deals_with_trades_count if deals_with_trades_count > 0 else 0
    
    # Use status-based count for verification (only our deals, not ghost deals)
    deals_executed = sum(1 for d in all_deals if d.get("status") == "executed")
    deals_not_executed = total_deals - deals_executed
    
    # Create verification table with progress information
    table = Table(
        title="Final Verification Results",
        box=box.DOUBLE,
        show_header=True,
        header_style="bold magenta"
    )
    table.add_column("Deal ID", style="cyan", width=12)
    table.add_column("Amount", justify="right", style="green")
    table.add_column("Borrower", style="yellow", width=20)
    table.add_column("Trades", justify="center", width=8)
    table.add_column("Progress", style="cyan", width=24)
    table.add_column("Result", justify="center", width=16)
    
    for deal in all_deals:
        deal_id = deal["id"][:8] + "..."
        amount = f"${deal['amount']:,.2f}"
        borrower = deal["borrower"][:20]
        deal_status = deal.get("status", "unknown")
        trades = deal.get("trades", [])
        trade_count = len(trades)
        
        # Determine result based on actual deal status
        if deal_status == "executed":
            result = f"[green]{ProcessingStatus.PROCESSED} Complete[/green]"
            trade_str = f"[green]{trade_count}[/green]"
        elif deal_status == "pending":
            result = f"[yellow]{ProcessingStatus.PROCESSING} Processing[/yellow]"
            trade_str = f"[yellow]{trade_count}[/yellow]"
        else:
            result = f"[red]{ProcessingStatus.ERROR} Not Started[/red]"
            trade_str = f"[dim]{trade_count}[/dim]"
        
        # Calculate progress from trade data
        progress_str = ""
        if trades and trade_count > 0:
            last_trade = trades[-1]
            # Check if progress fields exist and are not None
            if (last_trade.get("totalTradesCount") is not None and 
                last_trade.get("amountTradedSoFar") is not None):
                trade_idx = last_trade.get("tradeIndex") or trade_count
                total_count = last_trade.get("totalTradesCount") or trade_count
                amount_so_far = last_trade.get("amountTradedSoFar") or 0
                deal_amount = last_trade.get("totalDealAmount") or deal.get("amount", 0)
                progress_str = f"{trade_idx}/{total_count} | ${amount_so_far:,.0f}/{deal_amount:,.0f}"
            else:
                # Fallback if progress fields not available or None
                progress_str = f"{trade_count} trades"
        else:
            progress_str = "[dim]waiting...[/dim]"
        
        table.add_row(deal_id, amount, borrower, trade_str, progress_str, result)
    
    console.print()
    console.print(table)
    console.print()
    
    # Summary panel - use status-based verification
    if deals_not_executed == 0:
        result_text = "[bold green]✓ 100% DATA INTEGRITY[/bold green]\n\n"
    else:
        result_text = "[bold red]✗ DATA LOSS DETECTED[/bold red]\n\n"
    
    result_text += f"Total Deals Created:     {total_deals}\n"
    result_text += f"Deals Executed:          {deals_executed}\n"
    result_text += f"Deals Not Executed:      {deals_not_executed}\n"
    result_text += f"Total Trades Generated:  {total_trades}\n"
    result_text += f"Average Trades/Deal:     {avg_trades:.1f}\n"
    
    # Show trade distribution
    if trade_counts:
        dist_str = ", ".join(f"{count}:{num}" for count, num in sorted(trade_counts.items()))
        result_text += f"Trade Distribution:      {dist_str}\n"
    
    if deals_not_executed == 0:
        result_text += "\n[bold green]SUCCESS: Zero data loss demonstrated![/bold green]\n"
        result_text += "[dim]All deals created during downtime were successfully processed.[/dim]"
    else:
        result_text += f"\n[bold red]FAILURE: {deals_not_executed} deals were not fully executed![/bold red]"
        if stats['pending'] > 0:
            result_text += f"\n[yellow]Note: {stats['pending']} deals still pending (may need more time)[/yellow]"
    
    panel = Panel(
        result_text,
        title="[bold]📊 FINAL RESULTS[/bold]",
        border_style="green" if deals_not_executed == 0 else "red",
        box=box.DOUBLE,
        padding=(1, 2)
    )
    console.print(panel)
    console.print()
    
    # Final banner
    if deals_not_executed == 0:
        print_banner(
            "🎉 DEMO COMPLETE - 100% SUCCESS! 🎉",
            "Resilience proven: Zero data loss during service downtime"
        )
    else:
        print_banner(
            "❌ DEMO FAILED",
            f"{deals_not_executed} deals were not fully executed (executed: {deals_executed}/{total_deals})"
        )


async def cleanup_database(docker_cmd: str) -> bool:
    """Clean up database and Redis before starting demo.
    
    This function ensures a clean slate by:
    1. Stopping services to prevent event republishing during cleanup
    2. Cleaning MongoDB and Redis while services are stopped
    3. Starting services back up
    4. Verifying services are healthy
    5. Verifying database is actually empty (status-based validation)
    
    Returns:
        True if cleanup successful and database verified empty, False otherwise
    """
    console.print("[bold]Cleaning up database and Redis...[/bold]")
    
    try:
        # Step 1: Stop services first to prevent in-flight events
        console.print("[dim]Stopping services to prevent event republishing...[/dim]")
        cmd = docker_cmd.split() + ["stop", "trading-svc", "deals-svc"]
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=30
        )
        if result.returncode == 0:
            console.print("[green]✓[/green] Services stopped")
        else:
            console.print(f"[yellow]⚠[/yellow] Service stop warning: {result.stderr}")
        
        # Step 2: Clean MongoDB while services are stopped
        console.print("[dim]Cleaning MongoDB...[/dim]")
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
        else:
            console.print(f"[yellow]⚠[/yellow] MongoDB cleanup warning: {result.stderr}")
        
        # Step 3: Clean Redis while services are stopped
        console.print("[dim]Cleaning Redis...[/dim]")
        result = subprocess.run(
            ["docker", "exec", "microservices-arc-redis-1", "redis-cli", "FLUSHALL"],
            capture_output=True,
            text=True,
            timeout=10
        )
        if result.returncode == 0:
            console.print("[green]✓[/green] Redis cleared")
        else:
            console.print(f"[yellow]⚠[/yellow] Redis cleanup warning: {result.stderr}")
        
        # Step 4: Start services back up
        console.print("[dim]Starting services...[/dim]")
        cmd = docker_cmd.split() + ["start", "trading-svc", "deals-svc"]
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=30
        )
        if result.returncode == 0:
            console.print("[green]✓[/green] Services started")
        else:
            console.print(f"[yellow]⚠[/yellow] Service start warning: {result.stderr}")
        
        # Step 5: Wait for services to become healthy (status-based with retries)
        console.print("[dim]Waiting for services to become healthy...[/dim]")
        max_wait = 30  # 30 seconds should be enough for services to initialize
        deals_healthy = False
        trading_healthy = False
        
        for attempt in range(max_wait):
            if not deals_healthy:
                try:
                    async with httpx.AsyncClient(timeout=2.0) as client:
                        response = await client.get(DEALS_HEALTH_URL)
                        if response.status_code == 200:
                            console.print(f"[green]✓[/green] Deals Service healthy after {attempt + 1}s")
                            deals_healthy = True
                except Exception:
                    pass
            
            if not trading_healthy:
                try:
                    async with httpx.AsyncClient(timeout=2.0) as client:
                        response = await client.get(TRADING_HEALTH_URL)
                        if response.status_code == 200:
                            console.print(f"[green]✓[/green] Trading Service healthy after {attempt + 1}s")
                            trading_healthy = True
                except Exception:
                    pass
            
            # Both healthy? Exit early
            if deals_healthy and trading_healthy:
                break
            
            await asyncio.sleep(1)
        
        if not deals_healthy or not trading_healthy:
            console.print(f"[yellow]⚠[/yellow] Warning: Some services not healthy after {max_wait}s")
            if not deals_healthy:
                console.print("[yellow]  - Deals Service not responding[/yellow]")
            if not trading_healthy:
                console.print("[yellow]  - Trading Service not responding[/yellow]")
        
        # Step 6: Verify database is actually empty (critical!)
        console.print("[dim]Verifying database is empty...[/dim]")
        if not await verify_database_empty(max_retries=3, retry_delay=2):
            console.print("[red]✗[/red] Database cleanup failed - ghost deals detected!")
            return False
        
        console.print()
        console.print("[bold green]✓ Database cleanup complete and verified![/bold green]")
        console.print()
        return True
    except Exception as e:
        console.print(f"[red]✗[/red] Error during cleanup: {e}")
        console.print("[yellow]⚠[/yellow] Continuing anyway...")
        console.print()
        return False


async def main() -> None:
    """Main demo execution."""
    # Welcome
    print_banner(
        "MICROSERVICES RESILIENCE DEMO",
        "Demonstrating zero data loss during service failures"
    )
    
    console.print("[bold]Demo Objectives:[/bold]")
    console.print("  1. Create 15 deals total (5 in each phase)")
    console.print("  2. Shut down trading service during phase 2")
    console.print("  3. Bring service back online in phase 3")
    console.print("  4. Verify ALL 15 deals are processed (zero loss)")
    console.print()
    
    # Check docker compose command first
    docker_cmd = await check_docker_compose_command()
    
    # Clean up database before starting
    await cleanup_database(docker_cmd)
    
    # Pre-flight checks
    print_narrator("Running pre-flight checks...", style="bold blue")
    
    if not await check_gateway():
        console.print("[red]Gateway is not available. Please start it first.[/red]")
        console.print("[yellow]Run: docker-compose up gateway[/yellow]")
        sys.exit(1)
    
    if not await check_service_health(DEALS_HEALTH_URL, "Deals Service"):
        console.print("[red]Deals service is not available.[/red]")
        sys.exit(1)
    
    if not await check_service_health(TRADING_HEALTH_URL, "Trading Service"):
        console.print("[red]Trading service is not available.[/red]")
        sys.exit(1)
    
    console.print()
    console.print("[bold green]✓ All pre-flight checks passed![/bold green]")
    console.print()
    
    # Track all deals
    all_deals: List[Dict[str, Any]] = []
    
    # Execute phases
    try:
        await phase_1_baseline(all_deals)
        await phase_2_downtime(all_deals, docker_cmd)
        await phase_3_recovery(all_deals, docker_cmd)
        await phase_4_verification(all_deals)
    except KeyboardInterrupt:
        console.print()
        console.print("[yellow]Demo interrupted by user[/yellow]")
        sys.exit(1)
    except Exception as e:
        console.print()
        console.print(f"[red]Demo failed with error: {e}[/red]")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())

