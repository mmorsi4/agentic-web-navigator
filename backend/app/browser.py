"""
Browser Controller
==================
Uses Playwright to control a real Chromium browser instance.
Provides screenshot capture and action execution without relying on
cross-origin iframe hacks.

This is the standard approach used by computer-use agents (WebVoyager,
SeeAct, etc.) — control a real browser, take real screenshots, execute
real interactions.
"""

from __future__ import annotations
import asyncio
import base64
import logging

from playwright.async_api import async_playwright, Browser, Page, Playwright

from app.models import Action

logger = logging.getLogger(__name__)


class BrowserController:
    """Controls a headless Chromium browser via Playwright."""

    def __init__(self):
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._page: Page | None = None

    @property
    def page(self) -> Page | None:
        return self._page

    async def start(
        self,
        url: str,
        width: int = 1280,
        height: int = 720,
        headless: bool = True,
    ) -> None:
        """Launch browser and navigate to the initial URL."""
        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(
            headless=headless,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
            ],
        )
        self._page = await self._browser.new_page(
            viewport={"width": width, "height": height},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
        )

        logger.info("Browser started, navigating to %s", url)
        try:
            await self._page.goto(url, wait_until="domcontentloaded", timeout=15000)
        except Exception as e:
            logger.warning("Navigation warning (continuing): %s", e)

        # Give the page a moment to render
        await asyncio.sleep(1)

    async def screenshot_b64(self) -> str:
        """Capture the current page as a base64-encoded PNG."""
        if not self._page:
            raise RuntimeError("Browser not started")
        screenshot_bytes = await self._page.screenshot(type="png")
        return base64.b64encode(screenshot_bytes).decode("utf-8")

    async def execute_action(self, action: Action) -> bool:
        """Execute a single action on the page. Returns True on success."""
        if not self._page:
            raise RuntimeError("Browser not started")

        page = self._page

        try:
            match action.type:
                case "click":
                    assert action.coordinates
                    await page.mouse.click(
                        action.coordinates.x, action.coordinates.y
                    )

                case "double_click":
                    assert action.coordinates
                    await page.mouse.dblclick(
                        action.coordinates.x, action.coordinates.y
                    )

                case "right_click":
                    assert action.coordinates
                    await page.mouse.click(
                        action.coordinates.x,
                        action.coordinates.y,
                        button="right",
                    )

                case "type":
                    text = action.text or ""
                    await page.keyboard.type(text, delay=30)

                case "key":
                    key_combo = action.text or ""
                    await page.keyboard.press(key_combo)

                case "scroll":
                    x = action.coordinates.x if action.coordinates else 640
                    y = action.coordinates.y if action.coordinates else 360
                    amount = action.amount or 300
                    # Move mouse to scroll position first
                    await page.mouse.move(x, y)
                    delta_x, delta_y = 0, 0
                    match action.direction:
                        case "down":
                            delta_y = amount
                        case "up":
                            delta_y = -amount
                        case "right":
                            delta_x = amount
                        case "left":
                            delta_x = -amount
                    await page.mouse.wheel(delta_x, delta_y)

                case "hover":
                    assert action.coordinates
                    await page.mouse.move(
                        action.coordinates.x, action.coordinates.y
                    )

                case "drag":
                    assert action.coordinates and action.drag_to
                    await page.mouse.move(
                        action.coordinates.x, action.coordinates.y
                    )
                    await page.mouse.down()
                    await page.mouse.move(
                        action.drag_to.x, action.drag_to.y, steps=10
                    )
                    await page.mouse.up()

                case "wait":
                    ms = action.duration_ms or 1000
                    await asyncio.sleep(ms / 1000)

                case "done" | "fail" | "step_complete":
                    pass  # No browser action needed

                case "navigate":
                    url = action.text or ""
                    if url:
                        logger.info("Navigating to: %s", url)
                        try:
                            await page.goto(
                                url,
                                wait_until="domcontentloaded",
                                timeout=15000,
                            )
                            await asyncio.sleep(1)
                        except Exception as nav_e:
                            logger.warning("Navigation warning: %s", nav_e)

            logger.info("Executed action: %s", action.type)
            return True

        except Exception as e:
            logger.error("Action execution failed: %s — %s", action.type, e)
            return False

    async def navigate(self, url: str) -> None:
        """Navigate to a new URL."""
        if not self._page:
            raise RuntimeError("Browser not started")
        await self._page.goto(url, wait_until="domcontentloaded", timeout=15000)
        await asyncio.sleep(1)

    async def stop(self) -> None:
        """Shut down the browser."""
        if self._browser:
            await self._browser.close()
            self._browser = None
        if self._playwright:
            await self._playwright.stop()
            self._playwright = None
        self._page = None
        logger.info("Browser stopped")
