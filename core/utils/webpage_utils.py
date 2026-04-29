import json
import asyncio
from playwright.async_api import async_playwright


async def capture_webpage_playwright(url, ignore_ssl=False):
    """
    Capture a screenshot of a webpage using Playwright

    Args:
        url (str): The URL of the webpage to visit
        ignore_ssl (bool): Ignore HTTPS errors
    """
    async with async_playwright() as p:
        browser = None
        context = None
        try:
            # Launch arguments for ignoring SSL
            args = None
            if ignore_ssl:
                args = [
                    '--ignore-certificate-errors',  # Ignore HTTPS certificate errors
                    '--ignore-ssl-errors',
                    '--disable-web-security',
                    '--allow-running-insecure-content'
                ]

            # Launch browser
            browser = await p.chromium.launch(
                headless=True,
                args=args
            )
            
            # Create a context, ignoring HTTPS errors
            context = await browser.new_context(ignore_https_errors=ignore_ssl)
            page = await context.new_page()

            # Set viewport size: 1920x1080, 2560x1440, 4096x2160, 7680x4320
            await page.set_viewport_size({"width": 1920, "height": 1080})
            
            # Navigate to the webpage
            print(f"Visiting: {url}")
            await page.goto(url, wait_until="networkidle", timeout=60000)
            
            # Get page title
            title = await page.title()
            
            # Take a full-page screenshot
            img_bytes = await page.screenshot(full_page=True)
            
            return True, title, img_bytes
            
        except Exception as e:
            err_msg = str(e)
            print(f"Screenshot failed: {err_msg}")
            return False, err_msg, None
        finally:
            # Ensure resources are properly cleaned up
            if context:
                await context.close()
            if browser:
                await browser.close()


if __name__ == "__main__":
    _, _, image_bytes = asyncio.run(capture_webpage_playwright('https://google.com'))
    with open('image.png', 'wb') as f:
        f.write(image_bytes)
