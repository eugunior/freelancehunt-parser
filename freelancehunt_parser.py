"""
Freelancehunt Project Parser.
Monitors new non-premium projects and sends Telegram notifications.
"""

import os
import asyncio
from datetime import datetime
from dataclasses import dataclass, field

from curl_cffi import requests
from bs4 import BeautifulSoup
import pandas as pd
from telethon import TelegramClient

from config import (
    BOT_TOKEN,
    NOTIFY_CHAT_ID,
    PROXY_STRING,
    USER_AGENT,
    TARGET_URL,
    CHECK_INTERVAL,
    ALLOW_LIST_MODE,
    CSV_FILE,
    DEBUG_MODE,
)


# =============================================================================
# CONSTANTS (rarely changed)
# =============================================================================

DATA_DIR = "data"
DEBUG_HTML_FILE = "debug_response.html"
BLACKLIST_FILE = os.path.join(DATA_DIR, "blacklist.txt")
ALLOWLIST_FILE = os.path.join(DATA_DIR, "allowlist.txt")
SESSION_NAME = "bot_session"

HEADERS = {
    'accept': 'text/html',
    'accept-language': 'ru-RU,ru;q=0.9',
    'upgrade-insecure-requests': '1',
    'user-agent': USER_AGENT
}


# =============================================================================
# DATA CLASSES
# =============================================================================

@dataclass
class Project:
    """Represents a freelance project."""
    title: str
    url: str
    categories: list[str] = field(default_factory=list)

    @property
    def categories_str(self) -> str:
        """Returns categories as comma-separated string."""
        return ', '.join(self.categories) if self.categories else ''


# =============================================================================
# CLASSES
# =============================================================================

class ProxyManager:
    """Handles proxy configuration for HTTP requests."""

    def __init__(self, proxy_string: str | None):
        self.proxy_string = proxy_string

    def get_proxy_dict(self) -> dict | None:
        """Converts proxy string to dictionary format for curl_cffi."""
        if not self.proxy_string:
            return None

        parts = self.proxy_string.split(':')

        if len(parts) == 4:
            ip, port, user, password = parts
            proxy_url = f'http://{user}:{password}@{ip}:{port}'
            return {'http': proxy_url, 'https': proxy_url}

        if len(parts) == 2:
            ip, port = parts
            proxy_url = f'http://{ip}:{port}'
            return {'http': proxy_url, 'https': proxy_url}

        return None


class CategoryFilter:
    """Handles category-based project filtering."""

    def __init__(self, blacklist_path: str, allowlist_path: str, use_allowlist: bool):
        self.blacklist_path = blacklist_path
        self.allowlist_path = allowlist_path
        self.use_allowlist = use_allowlist

    def load_categories(self, filepath: str) -> set[str]:
        """Loads category list from file (one category per line)."""
        if not os.path.exists(filepath):
            return set()

        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                lines = f.readlines()

            categories = set()
            for line in lines:
                line = line.strip()
                # Skip empty lines and comments
                if line and not line.startswith('#'):
                    categories.add(line.lower())

            return categories

        except Exception as e:
            print(f"[{datetime.now()}] Error reading {filepath}: {e}")
            return set()

    def reload_lists(self) -> tuple[set[str], set[str]]:
        """Reloads both blacklist and allowlist from files."""
        blacklist = self.load_categories(self.blacklist_path)
        allowlist = self.load_categories(self.allowlist_path)
        return blacklist, allowlist

    def is_allowed(self, project: Project, blacklist: set[str], allowlist: set[str]) -> bool:
        """
        Checks if project passes category filter.

        Allowlist mode: pass only if at least one category is in allowlist.
        Blacklist mode: pass if no category is in blacklist.
        """
        project_cats_lower = [c.lower() for c in project.categories]

        if self.use_allowlist:
            # Allowlist mode: pass only allowed categories
            if not allowlist:
                return True
            return any(cat in allowlist for cat in project_cats_lower)

        # Blacklist mode: block forbidden categories
        if not blacklist:
            return True
        return not any(cat in blacklist for cat in project_cats_lower)


class TelegramNotifier:
    """Handles Telegram notifications."""

    def __init__(self, session_name: str, bot_token: str, chat_id: int):
        self.session_name = session_name
        self.bot_token = bot_token
        self.chat_id = chat_id
        self.client: TelegramClient | None = None

    async def connect(self) -> None:
        """Initializes and connects Telegram client."""
        self.client = TelegramClient(self.session_name, api_id=1, api_hash="1")
        await self.client.start(bot_token=self.bot_token)
        print(f"[{datetime.now()}] Telegram bot connected")

    async def disconnect(self) -> None:
        """Disconnects Telegram client."""
        if self.client:
            await self.client.disconnect()

    async def send_notification(self, project: Project) -> None:
        """Sends project notification to Telegram."""
        if self.client is None:
            return

        try:
            message = f'🆕 <a href="{project.url}">{project.title}</a>'
            if project.categories:
                message += f"\n\n📁 {project.categories_str}"

            await self.client.send_message(
                self.chat_id,
                message,
                parse_mode='html',
                link_preview=False
            )

        except Exception as e:
            print(f"[{datetime.now()}] Telegram send error: {e}")


class PageFetcher:
    """Handles HTTP page fetching."""

    def __init__(self, headers: dict, proxy_manager: ProxyManager):
        self.headers = headers
        self.proxy_manager = proxy_manager

    def fetch(self, url: str) -> str | None:
        """Fetches HTML page content using curl_cffi with proxy."""
        try:
            proxy = self.proxy_manager.get_proxy_dict()
            response = requests.get(
                url,
                headers=self.headers,
                impersonate="chrome",
                proxies=proxy
            )
            response.raise_for_status()
            return response.text

        except Exception as e:
            print(f"[{datetime.now()}] Request error: {e}")
            return None


class ProjectParser:
    """Parses projects from HTML content."""

    BASE_URL = "https://freelancehunt.com"

    def parse(self, html: str) -> list[Project]:
        """
        Parses non-premium projects from HTML.
        Premium projects contain <span class="label color-orange">.
        """
        soup = BeautifulSoup(html, 'lxml')
        projects = []

        table = soup.find('table', class_='project-list')
        if not table:
            print(f"[{datetime.now()}] Project table not found")
            return projects

        tbody = table.find('tbody')
        if not tbody:
            print(f"[{datetime.now()}] tbody not found")
            return projects

        rows = tbody.find_all('tr')

        for row in rows:
            project = self._parse_row(row)
            if project:
                projects.append(project)

        return projects

    def _parse_row(self, row) -> Project | None:
        """Parses a single table row into a Project."""
        # Check for premium label (orange badge)
        premium_label = row.find(
            'span',
            class_=lambda c: c and 'label' in c and 'color-orange' in c
        )
        if premium_label:
            return None

        # Find title in h2
        h2 = row.find('h2', class_='header-as-plain-text')
        if not h2:
            return None

        link = h2.find('a')
        if not link:
            return None

        title = link.get_text(strip=True)
        if not title:
            return None

        # Get project URL
        project_url = link.get('href', '')
        if project_url and not project_url.startswith('http'):
            project_url = self.BASE_URL + project_url

        # Find categories in <small> - links with /projects/skill/
        categories = []
        small = row.find('small')
        if small:
            category_links = small.find_all(
                'a',
                href=lambda h: h and '/projects/skill/' in h
            )
            for cat_link in category_links:
                cat_name = cat_link.get_text(strip=True)
                if cat_name:
                    categories.append(cat_name)

        return Project(title=title, url=project_url, categories=categories)


class ProjectStorage:
    """Handles project storage in CSV file."""

    def __init__(self, csv_path: str):
        self.csv_path = csv_path

    def load_known_titles(self) -> set[str]:
        """Loads known project titles from CSV."""
        if not os.path.exists(self.csv_path):
            return set()

        try:
            df = pd.read_csv(self.csv_path, sep=';')
            return set(df['title'].tolist())
        except Exception as e:
            print(f"[{datetime.now()}] CSV read error: {e}")
            return set()

    def save_projects(self, projects: list[Project], known_titles: set[str]) -> None:
        """Saves new projects to CSV."""
        new_entries = []
        timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        for project in projects:
            if project.title not in known_titles:
                new_entries.append({
                    'timestamp': timestamp,
                    'title': project.title,
                    'url': project.url,
                    'categories': project.categories_str
                })

        if not new_entries:
            return

        df_new = pd.DataFrame(new_entries)

        if os.path.exists(self.csv_path):
            df_new.to_csv(
                self.csv_path,
                mode='a',
                header=False,
                index=False,
                encoding='utf-8',
                sep=';'
            )
        else:
            df_new.to_csv(
                self.csv_path,
                index=False,
                encoding='utf-8',
                sep=';'
            )


class FreelancehuntMonitor:
    """Main application class that orchestrates the monitoring process."""

    def __init__(self):
        self.proxy_manager = ProxyManager(PROXY_STRING)
        self.fetcher = PageFetcher(HEADERS, self.proxy_manager)
        self.parser = ProjectParser()
        self.storage = ProjectStorage(CSV_FILE)
        self.category_filter = CategoryFilter(
            BLACKLIST_FILE,
            ALLOWLIST_FILE,
            ALLOW_LIST_MODE
        )
        self.notifier = TelegramNotifier(SESSION_NAME, BOT_TOKEN, NOTIFY_CHAT_ID)
        self.known_titles: set[str] = set()

    async def run(self) -> None:
        """Main monitoring loop."""
        self._print_startup_info()

        await self.notifier.connect()
        self.known_titles = self.storage.load_known_titles()

        print(f"[{datetime.now()}] Loaded {len(self.known_titles)} known projects from CSV")

        try:
            while True:
                await self._check_for_new_projects()
                print(f"[{datetime.now()}] Next check in {CHECK_INTERVAL} seconds...")
                await asyncio.sleep(CHECK_INTERVAL)

        except KeyboardInterrupt:
            print(f"\n[{datetime.now()}] Stopping monitor...")

        finally:
            await self.notifier.disconnect()

    def _print_startup_info(self) -> None:
        """Prints startup information."""
        filter_mode = "ALLOWLIST" if ALLOW_LIST_MODE else "BLACKLIST"
        proxy_status = "enabled" if PROXY_STRING else "disabled"

        print(f"[{datetime.now()}] Starting Freelancehunt monitor")
        print(f"[{datetime.now()}] Check interval: {CHECK_INTERVAL} seconds")
        print(f"[{datetime.now()}] Filter mode: {filter_mode}")
        print(f"[{datetime.now()}] Proxy: {proxy_status}")
        print("-" * 60)

    async def _check_for_new_projects(self) -> None:
        """Performs a single check for new projects."""
        # Reload category lists (to pick up changes)
        blacklist, allowlist = self.category_filter.reload_lists()

        if ALLOW_LIST_MODE:
            print(f"\n[{datetime.now()}] Allowlist: {len(allowlist)} categories")
        else:
            print(f"\n[{datetime.now()}] Blacklist: {len(blacklist)} categories")

        print(f"[{datetime.now()}] Fetching page...")
        html = self.fetcher.fetch(TARGET_URL)

        if html is None:
            print(f"[{datetime.now()}] Failed to fetch page, retrying in {CHECK_INTERVAL} sec")
            return

        # Save HTML for debugging
        if DEBUG_MODE:
            self._save_debug_html(html)

        # Parse projects
        current_projects = self.parser.parse(html)
        print(f"[{datetime.now()}] Found {len(current_projects)} non-premium projects")

        # Find new projects
        new_projects = [
            p for p in current_projects
            if p.title not in self.known_titles
        ]

        if new_projects:
            await self._process_new_projects(new_projects, blacklist, allowlist)
        else:
            print(f"[{datetime.now()}] No new projects")

    async def _process_new_projects(
        self,
        new_projects: list[Project],
        blacklist: set[str],
        allowlist: set[str]
    ) -> None:
        """Processes and notifies about new projects."""
        print(f"\n[{datetime.now()}] === NEW PROJECTS ({len(new_projects)}) ===")

        notified_count = 0

        for project in new_projects:
            cat_str = f" [{project.categories_str}]" if project.categories else ""

            if self.category_filter.is_allowed(project, blacklist, allowlist):
                print(f"  ✓ {project.title}{cat_str}")
                await self.notifier.send_notification(project)
                notified_count += 1
            else:
                print(f"  ✗ {project.title}{cat_str} [FILTERED]")

        print(f"\n[{datetime.now()}] Notifications sent: {notified_count}")
        print("=" * 60)

        # Save all projects to CSV (regardless of filter)
        self.storage.save_projects(new_projects, self.known_titles)

        # Update known titles
        self.known_titles.update(p.title for p in new_projects)

    def _save_debug_html(self, html: str) -> None:
        """Saves HTML content to debug file."""
        with open(DEBUG_HTML_FILE, 'w', encoding='utf-8') as f:
            f.write(html)
        print(f"[{datetime.now()}] HTML saved to {DEBUG_HTML_FILE} ({len(html)} bytes)")


# =============================================================================
# ENTRY POINT
# =============================================================================

async def main():
    """Application entry point."""
    monitor = FreelancehuntMonitor()
    await monitor.run()


if __name__ == "__main__":
    asyncio.run(main())
