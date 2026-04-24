"""System tray bot for Linux/Windows - shows a robot icon in system tray."""

import sys
import threading
from pystray import Icon, Menu, MenuItem
from PIL import Image, ImageDraw


def create_robot_image():
    """Create a simple robot icon image."""
    width, height = 64, 64
    image = Image.new('RGB', (width, height), color='#4A90E2')
    draw = ImageDraw.Draw(image)
    # Simple robot face
    draw.ellipse([16, 16, 48, 48], fill='white')
    draw.ellipse([22, 26, 30, 34], fill='black')
    draw.ellipse([34, 26, 42, 34], fill='black')
    draw.rectangle([24, 40, 40, 44], fill='black')
    return image


class TrayBot:
    """System tray bot with menu."""

    def __init__(self, on_show=None, on_quit=None):
        self.on_show = on_show
        self.on_quit = on_quit
        self.icon = None

    def run(self):
        """Run the tray icon."""
        try:
            image = create_robot_image()
            menu = Menu(
                MenuItem('显示对话', lambda: self.on_show and self.on_show()),
                MenuItem('退出', lambda: self.on_quit and self.on_quit()),
            )
            self.icon = Icon('hackathon-agent', image, 'Hackathon Agent', menu)
            thread = threading.Thread(target=self.icon.run, daemon=True)
            thread.start()
        except Exception as e:
            print(f'Tray error: {e}')

    def stop(self):
        """Stop the tray icon."""
        if self.icon:
            self.icon.stop()
