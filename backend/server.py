from fastapi import FastAPI, APIRouter, HTTPException, BackgroundTasks
from fastapi.responses import StreamingResponse
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os
import logging
from pathlib import Path
from pydantic import BaseModel, Field, ConfigDict
from typing import List, Optional
import uuid
from datetime import datetime, timezone
import asyncio
import aiohttp
import aiofiles
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse
import json
import re

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# MongoDB connection
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

# Create the main app without a prefix
app = FastAPI()

# Create a router with the /api prefix
api_router = APIRouter(prefix="/api")

# Resources directory
RESOURCES_DIR = Path("/app/Resources")
RESOURCES_DIR.mkdir(exist_ok=True)

# Clone status store (in-memory for real-time updates)
clone_status = {}

# Define Models
class CloneRequest(BaseModel):
    url: str
    depth: int = Field(default=2, ge=0, le=10)
    same_domain_only: bool = True

class CloneStatus(BaseModel):
    model_config = ConfigDict(extra="ignore")
    
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    domain: str
    url: str
    depth: int
    same_domain_only: bool
    status: str  # "running", "completed", "failed"
    pages_crawled: int = 0
    pages_total: int = 0
    current_page: str = ""
    logs: List[str] = []
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: Optional[datetime] = None
    error: Optional[str] = None

class WebCrawler:
    def __init__(self, url: str, depth: int, same_domain_only: bool, clone_id: str):
        self.start_url = url
        self.max_depth = depth
        self.same_domain_only = same_domain_only
        self.clone_id = clone_id
        
        parsed = urlparse(url)
        self.domain = parsed.netloc
        self.base_url = f"{parsed.scheme}://{parsed.netloc}"
        
        self.output_dir = RESOURCES_DIR / self.domain
        self.output_dir.mkdir(exist_ok=True, parents=True)
        
        self.visited_urls = set()
        self.to_visit = [(url, 0)]
        self.assets_downloaded = set()
        
        self.session = None
        self.semaphore = asyncio.Semaphore(10)  # Limit concurrent requests
        
    def add_log(self, message: str):
        if self.clone_id in clone_status:
            clone_status[self.clone_id]['logs'].append(message)
            logger.info(f"[{self.clone_id}] {message}")
    
    def update_status(self, **kwargs):
        if self.clone_id in clone_status:
            clone_status[self.clone_id].update(kwargs)
    
    def is_same_domain(self, url: str) -> bool:
        return urlparse(url).netloc == self.domain
    
    def normalize_url(self, url: str) -> str:
        parsed = urlparse(url)
        return f"{parsed.scheme}://{parsed.netloc}{parsed.path}".rstrip('/')
    
    def get_local_path(self, url: str) -> Path:
        parsed = urlparse(url)
        path = parsed.path.lstrip('/')
        
        if not path or path.endswith('/'):
            path = path + 'index.html'
        
        # Handle query strings by converting to filename
        if parsed.query:
            path = path + '_' + parsed.query.replace('&', '_').replace('=', '-')
        
        return self.output_dir / path
    
    async def download_asset(self, url: str, referer: str = None) -> Optional[str]:
        """Download asset and return local path"""
        if url in self.assets_downloaded:
            return str(self.get_local_path(url).relative_to(self.output_dir))
        
        try:
            async with self.semaphore:
                headers = {'User-Agent': 'Mozilla/5.0', 'Referer': referer} if referer else {'User-Agent': 'Mozilla/5.0'}
                async with self.session.get(url, timeout=aiohttp.ClientTimeout(total=30), headers=headers) as response:
                    if response.status == 200:
                        local_path = self.get_local_path(url)
                        local_path.parent.mkdir(parents=True, exist_ok=True)
                        
                        content = await response.read()
                        async with aiofiles.open(local_path, 'wb') as f:
                            await f.write(content)
                        
                        self.assets_downloaded.add(url)
                        self.add_log(f"Downloaded asset: {url}")
                        return str(local_path.relative_to(self.output_dir))
        except Exception as e:
            self.add_log(f"Failed to download asset {url}: {str(e)}")
        
        return None
    
    def rewrite_links(self, soup: BeautifulSoup, base_url: str):
        """Rewrite all links to point to local files"""
        # Rewrite href links
        for tag in soup.find_all(['a', 'link'], href=True):
            original = tag['href']
            absolute_url = urljoin(base_url, original)
            
            if self.same_domain_only and not self.is_same_domain(absolute_url):
                continue
            
            local_path = self.get_local_path(absolute_url)
            tag['href'] = str(local_path.relative_to(self.output_dir))
        
        # Rewrite src links
        for tag in soup.find_all(['img', 'script', 'iframe', 'source'], src=True):
            original = tag['src']
            absolute_url = urljoin(base_url, original)
            
            local_path = self.get_local_path(absolute_url)
            tag['src'] = str(local_path.relative_to(self.output_dir))
        
        # Rewrite CSS background images
        for tag in soup.find_all(style=True):
            style = tag['style']
            urls = re.findall(r'url\(["\']?([^"\')]+)["\']?\)', style)
            for url in urls:
                absolute_url = urljoin(base_url, url)
                local_path = self.get_local_path(absolute_url)
                relative = str(local_path.relative_to(self.output_dir))
                style = style.replace(url, relative)
            tag['style'] = style
    
    async def crawl_page(self, url: str, depth: int):
        """Crawl a single page"""
        if url in self.visited_urls or depth > self.max_depth:
            return
        
        if self.same_domain_only and not self.is_same_domain(url):
            self.add_log(f"Skipped (external): {url}")
            return
        
        self.visited_urls.add(url)
        self.update_status(current_page=url, pages_crawled=len(self.visited_urls))
        
        try:
            async with self.semaphore:
                async with self.session.get(url, timeout=aiohttp.ClientTimeout(total=30)) as response:
                    if response.status != 200:
                        self.add_log(f"Failed (status {response.status}): {url}")
                        return
                    
                    content_type = response.headers.get('Content-Type', '')
                    
                    if 'text/html' in content_type:
                        html = await response.text()
                        soup = BeautifulSoup(html, 'lxml')
                        
                        # Download CSS files
                        for link in soup.find_all('link', rel='stylesheet', href=True):
                            css_url = urljoin(url, link['href'])
                            await self.download_asset(css_url, url)
                        
                        # Download JS files
                        for script in soup.find_all('script', src=True):
                            js_url = urljoin(url, script['src'])
                            await self.download_asset(js_url, url)
                        
                        # Download images
                        for img in soup.find_all('img', src=True):
                            img_url = urljoin(url, img['src'])
                            await self.download_asset(img_url, url)
                        
                        # Download other assets
                        for source in soup.find_all('source', src=True):
                            source_url = urljoin(url, source['src'])
                            await self.download_asset(source_url, url)
                        
                        # Rewrite all links
                        self.rewrite_links(soup, url)
                        
                        # Save HTML
                        local_path = self.get_local_path(url)
                        local_path.parent.mkdir(parents=True, exist_ok=True)
                        
                        async with aiofiles.open(local_path, 'w', encoding='utf-8') as f:
                            await f.write(str(soup))
                        
                        self.add_log(f"Crawled: {url}")
                        
                        # Extract links for next level
                        if depth < self.max_depth:
                            for link in soup.find_all('a', href=True):
                                next_url = urljoin(url, link['href'])
                                normalized = self.normalize_url(next_url)
                                if normalized not in self.visited_urls:
                                    self.to_visit.append((normalized, depth + 1))
                    
                    else:
                        # Non-HTML content, just download
                        await self.download_asset(url, url)
        
        except asyncio.TimeoutError:
            self.add_log(f"Timeout: {url}")
        except Exception as e:
            self.add_log(f"Error crawling {url}: {str(e)}")
    
    async def start(self):
        """Start the crawling process"""
        self.add_log(f"Starting crawl of {self.start_url}")
        self.add_log(f"Max depth: {self.max_depth}, Same domain only: {self.same_domain_only}")
        
        connector = aiohttp.TCPConnector(limit=10)
        async with aiohttp.ClientSession(connector=connector) as session:
            self.session = session
            
            while self.to_visit:
                url, depth = self.to_visit.pop(0)
                await self.crawl_page(url, depth)
            
            self.add_log(f"Crawling complete. {len(self.visited_urls)} pages crawled.")
            self.add_log(f"Files saved to: /Resources/{self.domain}/")

async def run_crawler(clone_id: str, url: str, depth: int, same_domain_only: bool):
    """Background task to run crawler"""
    try:
        crawler = WebCrawler(url, depth, same_domain_only, clone_id)
        await crawler.start()
        
        # Update status in MongoDB
        clone_status[clone_id]['status'] = 'completed'
        clone_status[clone_id]['completed_at'] = datetime.now(timezone.utc).isoformat()
        
        await db.clones.update_one(
            {'id': clone_id},
            {'$set': dict(clone_status[clone_id])}
        )
        
    except Exception as e:
        clone_status[clone_id]['status'] = 'failed'
        clone_status[clone_id]['error'] = str(e)
        clone_status[clone_id]['completed_at'] = datetime.now(timezone.utc).isoformat()
        
        await db.clones.update_one(
            {'id': clone_id},
            {'$set': dict(clone_status[clone_id])}
        )

@api_router.post("/clone")
async def start_clone(request: CloneRequest, background_tasks: BackgroundTasks):
    """Start cloning a website"""
    clone_id = str(uuid.uuid4())
    parsed = urlparse(request.url)
    domain = parsed.netloc
    
    # Initialize status
    clone_status[clone_id] = {
        'id': clone_id,
        'domain': domain,
        'url': request.url,
        'depth': request.depth,
        'same_domain_only': request.same_domain_only,
        'status': 'running',
        'pages_crawled': 0,
        'pages_total': 0,
        'current_page': '',
        'logs': [],
        'created_at': datetime.now(timezone.utc).isoformat(),
        'completed_at': None,
        'error': None
    }
    
    # Save to MongoDB (create a copy to avoid contaminating in-memory data)
    await db.clones.insert_one(dict(clone_status[clone_id]))
    
    # Start crawling in background
    background_tasks.add_task(run_crawler, clone_id, request.url, request.depth, request.same_domain_only)
    
    return {'clone_id': clone_id, 'message': 'Cloning started'}

@api_router.get("/clone/{clone_id}/status")
async def get_clone_status(clone_id: str):
    """Get real-time status of a clone"""
    if clone_id in clone_status:
        # Return a clean copy to avoid ObjectId issues
        status_copy = dict(clone_status[clone_id])
        return status_copy
    
    # Check MongoDB
    clone = await db.clones.find_one({'id': clone_id}, {'_id': 0})
    if clone:
        # Ensure all datetime objects are strings
        if 'created_at' in clone and not isinstance(clone['created_at'], str):
            clone['created_at'] = clone['created_at'].isoformat()
        if 'completed_at' in clone and clone['completed_at'] and not isinstance(clone['completed_at'], str):
            clone['completed_at'] = clone['completed_at'].isoformat()
        return clone
    
    raise HTTPException(status_code=404, detail="Clone not found")

@api_router.get("/clone/{clone_id}/stream")
async def stream_clone_status(clone_id: str):
    """Stream real-time updates for a clone"""
    async def event_generator():
        last_log_count = 0
        
        while True:
            if clone_id in clone_status:
                status = clone_status[clone_id]
                
                # Send new logs
                if len(status['logs']) > last_log_count:
                    new_logs = status['logs'][last_log_count:]
                    for log in new_logs:
                        yield f"data: {json.dumps({'type': 'log', 'message': log})}\n\n"
                    last_log_count = len(status['logs'])
                
                # Send status update
                yield f"data: {json.dumps({'type': 'status', 'data': status})}\n\n"
                
                # Break if completed or failed
                if status['status'] in ['completed', 'failed']:
                    break
            else:
                break
            
            await asyncio.sleep(0.5)
    
    return StreamingResponse(event_generator(), media_type="text/event-stream")

@api_router.get("/clones")
async def list_clones():
    """List all cloned sites"""
    clones = await db.clones.find({}, {'_id': 0}).sort('created_at', -1).to_list(100)
    
    # Ensure all datetime objects are strings
    for clone in clones:
        if 'created_at' in clone and not isinstance(clone['created_at'], str):
            clone['created_at'] = clone['created_at'].isoformat()
        if 'completed_at' in clone and clone['completed_at'] and not isinstance(clone['completed_at'], str):
            clone['completed_at'] = clone['completed_at'].isoformat()
    
    return clones

@api_router.put("/clone/{domain}/update")
async def update_clone(domain: str, request: CloneRequest, background_tasks: BackgroundTasks):
    """Update/re-clone an existing site"""
    # Find existing clone
    existing = await db.clones.find_one({'domain': domain}, {'_id': 0})
    
    if not existing:
        raise HTTPException(status_code=404, detail="Domain not found")
    
    # Start new clone
    clone_id = str(uuid.uuid4())
    
    clone_status[clone_id] = {
        'id': clone_id,
        'domain': domain,
        'url': request.url,
        'depth': request.depth,
        'same_domain_only': request.same_domain_only,
        'status': 'running',
        'pages_crawled': 0,
        'pages_total': 0,
        'current_page': '',
        'logs': [],
        'created_at': datetime.now(timezone.utc).isoformat(),
        'completed_at': None,
        'error': None
    }
    
    await db.clones.insert_one(dict(clone_status[clone_id]))
    background_tasks.add_task(run_crawler, clone_id, request.url, request.depth, request.same_domain_only)
    
    return {'clone_id': clone_id, 'message': 'Re-cloning started'}

@api_router.get("/")
async def root():
    return {"message": "ShuWebClone API"}

# Include the router in the main app
app.include_router(api_router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_methods=["*"],
    allow_headers=["*"],
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()