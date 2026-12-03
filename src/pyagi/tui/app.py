from textual.app import App
from textual.screen import Screen

from pyagi.session import Session
from pyagi.tui.chat import ChatScreen


class PyagiApp(App):
    TITLE = "pyagi"

    def __init__(self, session: Session):
        super().__init__()
        self.session = session

    def get_default_screen(self) -> Screen:
        return ChatScreen(self.session)
