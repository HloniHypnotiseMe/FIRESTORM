"""Command-line interface."""
import asyncio
import json

import typer
from rich import print

from firestorm.config import Settings
from firestorm.orchestrator import Orchestrator

app = typer.Typer(help="FIRESTORM web intelligence")


@app.command()
def providers():
    """List enabled providers."""
    engine = Orchestrator.from_settings(Settings.from_env())
    for name in engine.available_providers():
        print(f"[green]•[/green] {name}")
    if not engine.available_providers():
        print("[yellow]No providers enabled[/yellow]")


@app.command()
def scrape(
    url: str,
    provider: str = typer.Option(None, help="Explicit provider name"),
    json_output: bool = typer.Option(False, "--json", help="Print normalized JSON"),
):
    """Collect one authorized public page."""
    result = asyncio.run(Orchestrator.from_settings(Settings.from_env()).scrape(url, provider))
    if json_output:
        print(json.dumps(result.model_dump(mode="json"), indent=2))
    else:
        print(f"[bold]{result.title or result.final_url}[/bold]")
        print(f"Provider: {result.provider} | HTTP: {result.status_code}")
        print(result.text[:1200])


if __name__ == "__main__":
    app()
