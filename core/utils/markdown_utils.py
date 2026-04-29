import mistune
from mistune import HTMLRenderer
from playwright.async_api import async_playwright
from pathlib import Path
import aiofiles


class CustomRenderer(HTMLRenderer):
    """Custom renderer to handle Mermaid code blocks"""
    
    def block_code(self, code, info=None):
        """Override code block rendering logic"""
        # Check if it's a Mermaid code block
        if info and info.strip().lower() == 'mermaid':
            # Return a Mermaid-specific div tag
            return f'<div class="mermaid">\n{code}\n</div>\n'
        
        # Use default rendering for other code blocks
        lang = info.strip() if info else ''
        lang_class = f' class="language-{lang}"' if lang else ''
        return f'<pre><code{lang_class}>{mistune.escape(code)}</code></pre>\n'


class MarkdownRenderer:
    def __init__(self, cache_dir: str = "./resource/md_cache"):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.browser = None
        self.context = None
        self.playwright = None
        
    async def initialize(self):
        """Initialize browser (reuse browser instance)"""
        if not self.browser:
            self.playwright = await async_playwright().start()
            self.browser = await self.playwright.chromium.launch()
            self.context = await self.browser.new_context()
            await self._download_resources()
    
    async def _download_resources(self):
        """Download and cache required resources"""
        resources = {
            'katex.min.css': 'https://cdn.jsdelivr.net/npm/katex@0.16.9/dist/katex.min.css',
            'katex.min.js': 'https://cdn.jsdelivr.net/npm/katex@0.16.9/dist/katex.min.js',
            'auto-render.min.js': 'https://cdn.jsdelivr.net/npm/katex@0.16.9/dist/contrib/auto-render.min.js',
            'highlight.min.css': 'https://cdnjs.cloudflare.com/ajax/libs/highlight.js/11.9.0/styles/github-dark.min.css',
            'highlight.min.js': 'https://cdnjs.cloudflare.com/ajax/libs/highlight.js/11.9.0/highlight.min.js',
            'mermaid.min.js': 'https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.min.js'
        }
        
        # Check if already cached
        all_cached = all((self.cache_dir / name).exists() for name in resources.keys())
        if all_cached:
            return
        
        # Download resources
        import aiohttp
        async with aiohttp.ClientSession() as session:
            for filename, url in resources.items():
                filepath = self.cache_dir / filename
                if not filepath.exists():
                    print(f"Downloading resource: {filename}")
                    async with session.get(url) as resp:
                        content = await resp.read()
                        async with aiofiles.open(filepath, 'wb') as f:
                            await f.write(content)
        
        print("Resource caching completed!")

    def _get_html_template(self, html_content: str) -> str:
        """Generate an HTML template using local resources"""
        # Read local resources
        katex_css = (self.cache_dir / 'katex.min.css').read_text()
        katex_js = (self.cache_dir / 'katex.min.js').read_text()
        auto_render_js = (self.cache_dir / 'auto-render.min.js').read_text()
        highlight_css = (self.cache_dir / 'highlight.min.css').read_text()
        highlight_js = (self.cache_dir / 'highlight.min.js').read_text()
        mermaid_js = (self.cache_dir / 'mermaid.min.js').read_text()

        return f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="UTF-8">
            <style>{katex_css}</style>
            <style>{highlight_css}</style>
            <style>
                body {{
                    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif;
                    line-height: 1.6;
                    color: #333;
                    max-width: 900px;
                    margin: 0 auto;
                    padding: 60px 80px;
                    background: white;
                }}
                #content {{
                    background: white;
                    padding: 20px;
                    border-radius: 12px;
                    box-shadow: 0 0 12px rgba(0,0,0,0.05);
                }}
                table {{
                    border-collapse: collapse;
                    width: 100%;
                    margin: 20px 0;
                }}
                table th, table td {{
                    border: 1px solid #ddd;
                    padding: 12px;
                    text-align: left;
                }}
                table th {{
                    background-color: #f6f8fa;
                    font-weight: 600;
                }}
                table tr:nth-child(even) {{
                    background-color: #f9f9f9;
                }}
                pre {{
                    background: #1e1e1e;
                    border-radius: 6px;
                    padding: 16px;
                    overflow-x: auto;
                    margin: 20px 0;
                }}
                code {{
                    font-family: 'Consolas', 'Monaco', 'Courier New', monospace;
                    font-size: 14px;
                }}
                p code, li code {{
                    background: #f6f8fa;
                    padding: 2px 6px;
                    border-radius: 3px;
                    color: #e83e8c;
                    font-size: 90%;
                }}
                h1, h2, h3, h4, h5, h6 {{
                    margin-top: 24px;
                    margin-bottom: 16px;
                    font-weight: 600;
                    line-height: 1.25;
                }}
                h1 {{ font-size: 2em; border-bottom: 1px solid #eaecef; padding-bottom: 0.3em; }}
                h2 {{ font-size: 1.5em; border-bottom: 1px solid #eaecef; padding-bottom: 0.3em; }}
                blockquote {{
                    border-left: 4px solid #ddd;
                    padding-left: 16px;
                    color: #666;
                    margin: 16px 0;
                }}
                /* Mermaid diagram styles */
                .mermaid {{
                    display: flex;
                    justify-content: center;
                    margin: 20px 0;
                    background: white;
                }}
            </style>
        </head>
        <body>
            <div id="content">{html_content}</div>
            <script>{mermaid_js}</script>
            <script>{katex_js}</script>
            <script>{auto_render_js}</script>
            <script>{highlight_js}</script>
            <script>
                // Initialize Mermaid (must be done before rendering)
                mermaid.initialize({{ 
                    startOnLoad: true,
                    theme: 'default',
                    securityLevel: 'loose',
                    flowchart: {{ useMaxWidth: true }}
                }});
                
                // Execute after DOM is fully loaded
                document.addEventListener('DOMContentLoaded', function() {{
                    // Highlight code
                    hljs.highlightAll();
                    
                    // Render math formulas
                    renderMathInElement(document.body, {{
                        delimiters: [
                            {{left: '$$', right: '$$', display: true}},
                            {{left: '$', right: '$', display: false}}
                        ],
                        throwOnError: false
                    }});
                }});
                
                // Wait for Mermaid rendering to complete
                mermaid.run().then(() => {{
                    window.renderComplete = true;
                }}).catch((err) => {{
                    console.error('Mermaid rendering error:', err);
                    window.renderComplete = true;
                }});
            </script>
        </body>
        </html>
        """

    async def markdown_to_image(self, markdown_text: str, width: int = 1920, height: int = 1080) -> bytes:
        """Convert Markdown to an image"""
        # Initialize
        await self.initialize()

        # Convert Markdown using custom renderer
        renderer = CustomRenderer()
        markdown = mistune.create_markdown(
            escape=False,
            renderer=renderer,
            plugins=['strikethrough', 'footnotes', 'table', 'task_lists']
        )
        html_content = markdown(markdown_text)

        # Generate full HTML
        full_html = self._get_html_template(html_content)

        # Reuse browser context
        page = await self.context.new_page()
        await page.set_viewport_size({"width": width, "height": height})
        await page.set_content(full_html, wait_until='domcontentloaded')

        # Wait for Mermaid rendering to complete
        try:
            await page.wait_for_function("window.renderComplete === true", timeout=5000)
            # Extra wait to ensure SVG is fully rendered
            await page.wait_for_timeout(500)
        except Exception as e:
            print(f"Warning: Rendering wait timed out - {e}")
            await page.wait_for_timeout(1000)

        # Take screenshot
        content = await page.query_selector('#content')
        screenshot_bytes = await content.screenshot(type='png')

        await page.close()

        return screenshot_bytes
    
    async def close(self):
        """Close browser"""
        if self.browser:
            await self.browser.close()
        if self.playwright:
            await self.playwright.stop()

md_render = MarkdownRenderer()
