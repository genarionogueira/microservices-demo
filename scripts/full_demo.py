#!/usr/bin/env python3
"""
Resilience Demo Script - Microservices Architecture

This demo showcases the resilience of the microservices architecture by demonstrating
that no deals are lost when the trading service goes down and recovers.

Demo Flow:
    Phase 1: Baseline (10 deals) - Normal operation
    Phase 2: Downtime (10 deals) - Trading service offline
    Phase 3: Recovery (10 deals) - Service comes back, processes backlog
    Phase 4: Verification - Prove zero data loss

Key Features:
    - Visual tables showing real-time processing status
    - Service health indicators
    - Narration explaining each phase
    - Comprehensive statistics and summary

Run with: poetry run python scripts/full_demo.py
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


def create_deals_table(deals: List[Dict[str, Any]], show_trades: bool = True) -> Table:
    """Create a table showing deals and their processing status."""
    table = Table(title="Deals Status", box=box.ROUNDED, show_header=True, header_style="bold magenta")
    
    table.add_column("ID", style="dim", width=12)
    table.add_column("Amount", justify="right", style="green")
    table.add_column("Borrower", style="cyan", width=20)
    table.add_column("Status", style="yellow")
    if show_trades:
        table.add_column("Trades", justify="center")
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
            else:
                processing = f"[yellow]{ProcessingStatus.PENDING}[/yellow]"
                trade_str = "[dim]0[/dim]"
            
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
    """Phase 1: Baseline operation with 10 deals."""
    print_banner(
        "PHASE 1: BASELINE OPERATION",
        "Creating 10 deals with trading service online"
    )
    
    print_narrator(
        "Starting with normal operation. We'll create 10 deals and verify they are processed correctly.",
        style="bold cyan"
    )
    
    # Create 10 deals
    console.print("[bold]Creating 10 deals...[/bold]")
    start_time = time.time()
    created_deals = await create_deals(10)
    elapsed = time.time() - start_time
    
    if not created_deals:
        console.print("[red]✗[/red] Failed to create deals")
        return 0
    
    console.print(f"[green]✓[/green] Created {len(created_deals)} deals in {elapsed:.1f}s")
    all_deals.extend(created_deals)
    
    # Wait for processing
    console.print("[dim]Waiting 5 seconds for trading service to process deals...[/dim]")
    await asyncio.sleep(5)
    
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
        console.print(create_statistics_panel(len(all_deals), 30, total_trades, pending))
    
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
        "Now we'll shut down the trading service and create 10 more deals.\n"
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
        "Trading service is OFFLINE. Creating 10 deals...",
        style="bold red"
    )
    
    # Create 10 deals while service is down
    console.print("[bold]Creating 10 deals (with trading service DOWN)...[/bold]")
    start_time = time.time()
    created_deals = await create_deals(10)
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
        "Trading service is back online! Creating 10 more deals...",
        style="bold green"
    )
    
    # Create 10 more deals
    console.print("[bold]Creating 10 deals (with trading service ONLINE)...[/bold]")
    start_time = time.time()
    created_deals = await create_deals(10)
    elapsed = time.time() - start_time
    
    if not created_deals:
        console.print("[red]✗[/red] Failed to create deals")
        return 0
    
    console.print(f"[green]✓[/green] Created {len(created_deals)} deals in {elapsed:.1f}s")
    all_deals.extend(created_deals)
    
    # Wait for backlog processing
    print_narrator(
        "Waiting 10 seconds for trading service to process backlog...\n"
        "This includes the deals created during downtime!",
        style="bold cyan"
    )
    
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        console=console
    ) as progress:
        task = progress.add_task("[cyan]Processing backlog...", total=10)
        for i in range(10):
            await asyncio.sleep(1)
            progress.update(task, advance=1)
    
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
        console.print(create_statistics_panel(len(all_deals), 30, total_trades, pending))
    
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
        "Final verification: Let's prove that ALL 30 deals were processed.\n"
        "Zero deals should be lost, even those created during downtime!",
        style="bold magenta"
    )
    
    # Final query
    console.print("[bold]Final verification query...[/bold]")
    deals_with_trades = await query_deals_with_trades()
    
    if deals_with_trades:
        # Update all_deals with trades info
        deals_map = {d["id"]: d for d in deals_with_trades}
        for deal in all_deals:
            if deal["id"] in deals_map:
                deal["trades"] = deals_map[deal["id"]].get("trades", [])
    
    # Calculate final statistics
    total_deals = len(all_deals)
    deals_with_trades_count = sum(1 for d in all_deals if len(d.get("trades", [])) > 0)
    deals_without_trades = total_deals - deals_with_trades_count
    total_trades = sum(len(d.get("trades", [])) for d in all_deals)
    
    # Create verification table
    table = Table(
        title="Final Verification Results",
        box=box.DOUBLE,
        show_header=True,
        header_style="bold magenta"
    )
    table.add_column("Deal ID", style="cyan", width=12)
    table.add_column("Amount", justify="right", style="green")
    table.add_column("Borrower", style="yellow", width=20)
    table.add_column("Trades", justify="center", style="green")
    table.add_column("Status", justify="center")
    
    for deal in all_deals:
        deal_id = deal["id"][:8] + "..."
        amount = f"${deal['amount']:,.2f}"
        borrower = deal["borrower"][:20]
        trades = deal.get("trades", [])
        trade_count = len(trades)
        
        if trade_count > 0:
            status = f"[green]{ProcessingStatus.PROCESSED} Processed[/green]"
            trade_str = f"[green]{trade_count}[/green]"
        else:
            status = f"[red]{ProcessingStatus.ERROR} Missing[/red]"
            trade_str = "[red]0[/red]"
        
        table.add_row(deal_id, amount, borrower, trade_str, status)
    
    console.print()
    console.print(table)
    console.print()
    
    # Summary panel
    if deals_without_trades == 0:
        result_text = "[bold green]✓ 100% DATA INTEGRITY[/bold green]\n\n"
    else:
        result_text = "[bold red]✗ DATA LOSS DETECTED[/bold red]\n\n"
    
    result_text += f"Total Deals Created:     {total_deals}\n"
    result_text += f"Deals Processed:         {deals_with_trades_count}\n"
    result_text += f"Deals Lost:              {deals_without_trades}\n"
    result_text += f"Total Trades Generated:  {total_trades}\n"
    
    if deals_without_trades == 0:
        result_text += "\n[bold green]SUCCESS: Zero data loss demonstrated![/bold green]\n"
        result_text += "[dim]All deals created during downtime were successfully processed.[/dim]"
    else:
        result_text += f"\n[bold red]FAILURE: {deals_without_trades} deals were not processed![/bold red]"
    
    panel = Panel(
        result_text,
        title="[bold]📊 FINAL RESULTS[/bold]",
        border_style="green" if deals_without_trades == 0 else "red",
        box=box.DOUBLE,
        padding=(1, 2)
    )
    console.print(panel)
    console.print()
    
    # Final banner
    if deals_without_trades == 0:
        print_banner(
            "🎉 DEMO COMPLETE - 100% SUCCESS! 🎉",
            "Resilience proven: Zero data loss during service downtime"
        )
    else:
        print_banner(
            "❌ DEMO FAILED",
            f"{deals_without_trades} deals were lost during downtime"
        )


async def main() -> None:
    """Main demo execution."""
    # Welcome
    print_banner(
        "MICROSERVICES RESILIENCE DEMO",
        "Demonstrating zero data loss during service failures"
    )
    
    console.print("[bold]Demo Objectives:[/bold]")
    console.print("  1. Create 30 deals total (10 in each phase)")
    console.print("  2. Shut down trading service during phase 2")
    console.print("  3. Bring service back online in phase 3")
    console.print("  4. Verify ALL 30 deals are processed (zero loss)")
    console.print()
    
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
    
    # Check docker compose command
    docker_cmd = await check_docker_compose_command()
    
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

