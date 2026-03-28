from typing import Any

from rich.console import Console
from rich.markdown import Markdown

from .client import LMStudioClient

console = Console()


class ChatSession:
    def __init__(
        self,
        client: LMStudioClient | None = None,
        system_prompt: str | None = None,
    ):
        self.client = client or LMStudioClient()
        self.messages: list[dict[str, Any]] = []
        if system_prompt:
            self.messages.append({"role": "system", "content": system_prompt})

    def send(self, user_input: str) -> str:
        self.messages.append({"role": "user", "content": user_input})
        response = self.client.chat(self.messages)
        content = response.choices[0].message.content or ""
        self.messages.append({"role": "assistant", "content": content})
        return content

    def display(self, text: str) -> None:
        console.print(Markdown(text))

    def run_interactive(self) -> None:
        console.print("[bold green]Chat started. Type 'exit' or Ctrl+C to quit.[/bold green]")
        while True:
            try:
                user_input = input("\nYou: ").strip()
            except (KeyboardInterrupt, EOFError):
                console.print("\n[yellow]Goodbye.[/yellow]")
                break
            if user_input.lower() in ("exit", "quit"):
                console.print("[yellow]Goodbye.[/yellow]")
                break
            if not user_input:
                continue
            response = self.send(user_input)
            console.print("\n[bold blue]Assistant:[/bold blue]")
            self.display(response)
