#!/usr/bin/env python3
"""Quick test of Phase 1 only - 5 deals, wait for all to execute."""

import asyncio
import sys
sys.path.insert(0, '/Users/genarionogueira/Documents/studies/microservices-arc')

from scripts.realtime_demo import (
    RealtimeDemo, subscribe_to_deals, check_gateway, 
    check_service_health, check_docker_compose_command,
    DEALS_HEALTH_URL, TRADING_HEALTH_URL, console
)
from rich.live import Live

async def test_phase1():
    """Test Phase 1 only."""
    demo = RealtimeDemo()
    
    # Pre-flight checks
    console.print("[bold cyan]Testing Phase 1: 5 deals → all executed[/bold cyan]\n")
    
    if not await check_gateway():
        console.print("[red]Gateway not available[/red]")
        sys.exit(1)
    
    if not await check_service_health(DEALS_HEALTH_URL):
        console.print("[red]Deals service not available[/red]")
        sys.exit(1)
    
    if not await check_service_health(TRADING_HEALTH_URL):
        console.print("[red]Trading service not available[/red]")
        sys.exit(1)
    
    demo.docker_cmd = await check_docker_compose_command()
    
    console.print("[green]✓ Pre-flight checks passed[/green]\n")
    
    # Start subscription
    subscription_task = asyncio.create_task(subscribe_to_deals(demo))
    await asyncio.sleep(2)
    
    with Live(demo.create_layout(), refresh_per_second=1, console=console) as live:
        demo.current_phase = "PHASE 1: BASELINE TEST"
        demo.phase_details = "Creating 5 deals..."
        demo.trading_service_status = "online"
        live.update(demo.create_layout())
        
        # Create 5 deals
        created = await demo.create_deals(5)
        created_count = len(created)
        console.print(f"\n[cyan]Created {created_count} deals via mutation[/cyan]")
        
        demo.phase_details = f"Waiting for all {created_count} deals to execute..."
        live.update(demo.create_layout())
        
        # Wait up to 2 minutes for all to execute
        import time
        start = time.time()
        while time.time() - start < 120:
            executed = sum(1 for d in demo.all_deals if d.get("status") == "executed")
            demo.phase_details = f"Executed: {executed}/{created_count}"
            live.update(demo.create_layout())
            
            if executed >= created_count:
                console.print(f"\n[green]✓ SUCCESS: All {created_count} deals executed![/green]")
                break
            
            await asyncio.sleep(1)
        else:
            executed = sum(1 for d in demo.all_deals if d.get("status") == "executed")
            console.print(f"\n[yellow]⚠ Timeout: {executed}/{created_count} executed[/yellow]")
        
        # Show final stats
        await asyncio.sleep(2)
        live.update(demo.create_layout())
        await asyncio.sleep(3)
    
    # Cleanup
    demo.running = False
    subscription_task.cancel()
    try:
        await subscription_task
    except asyncio.CancelledError:
        pass

if __name__ == "__main__":
    asyncio.run(test_phase1())

