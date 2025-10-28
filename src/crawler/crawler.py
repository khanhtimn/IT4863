"""Web crawler for vanban.chinhphu.vn"""

import re
import time
import json
import logging
from typing import List, Dict, Optional
from pathlib import Path
from datetime import datetime

import requests
from bs4 import BeautifulSoup
from tqdm import tqdm


class LegalDocumentCrawler:
    """Crawl and parse legal documents from vanban.chinhphu.vn"""

    def __init__(self, config):
        self.config = config
        self.logger = logging.getLogger(__name__)
        
        scraping_config = config.config.get('scraping', {})
        self.base_url = scraping_config.get('base_url', 'https://vanban.chinhphu.vn')
        self.search_url = scraping_config.get('search_url', 'https://vanban.chinhphu.vn/he-thong-van-ban')
        self.delay = scraping_config.get('delay', 1.0)
        self.max_retries = scraping_config.get('max_retries', 3)
        self.timeout = scraping_config.get('timeout', 30)
        
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'vi-VN,vi;q=0.9,en-US;q=0.8',
        })
        
        self.stats = {'pages_crawled': 0, 'documents_found': 0, 'errors': []}

    def crawl(self, max_pages: int = 2, output_file: Optional[str] = None) -> List[Dict]:
        """Crawl legal documents from search pages"""
        self.logger.info(f"Starting crawl: {max_pages} pages")
        print(f"\n{'='*80}\nCRAWLING VANBAN.CHINHPHU.VN\n{'='*80}")
        print(f"Target: {max_pages} pages\nURL: {self.search_url}\n")
        
        all_documents = []
        
        for page_num in tqdm(range(1, max_pages + 1), desc="Crawling pages"):
            try:
                documents = self._crawl_page(page_num)
                if not documents:
                    self.logger.warning(f"Page {page_num}: No documents found")
                    break
                
                all_documents.extend(documents)
                self.stats['pages_crawled'] += 1
                self.stats['documents_found'] += len(documents)
                
                if page_num < max_pages:
                    time.sleep(self.delay)
                    
            except Exception as e:
                self.logger.error(f"Error crawling page {page_num}: {e}")
                self.stats['errors'].append(f"Page {page_num}: {str(e)}")
        
        if output_file and all_documents:
            self._save_results(all_documents, output_file)
        
        self._print_summary()
        return all_documents

    def _crawl_page(self, page_num: int) -> List[Dict]:
        """Crawl a single page"""
        params = {'classid': 1, 'mode': 1, 'typegroupid': 3, 'page': page_num}
        
        for attempt in range(self.max_retries):
            try:
                response = self.session.get(self.search_url, params=params, timeout=self.timeout)
                response.raise_for_status()
                response.encoding = 'utf-8'
                
                documents = self._parse_search_results(response.text)
                self.logger.info(f"Page {page_num}: Found {len(documents)} documents")
                return documents
                
            except requests.exceptions.RequestException as e:
                self.logger.warning(f"Page {page_num}, attempt {attempt + 1} failed: {e}")
                if attempt == self.max_retries - 1:
                    raise
                time.sleep(self.delay * (attempt + 1))
        
        return []

    def get_document_detail(self, doc_url: str) -> Optional[Dict]:
        """Fetch document detail page"""
        try:
            response = self.session.get(doc_url, timeout=self.timeout)
            response.raise_for_status()
            response.encoding = 'utf-8'
            return self._parse_document_detail(response.text)
        except Exception as e:
            self.logger.error(f"Error getting document detail {doc_url}: {e}")
            return None

    def _parse_search_results(self, html: str) -> List[Dict]:
        """Parse search results page"""
        soup = BeautifulSoup(html, 'html.parser')
        documents = []
        
        # Try multiple selectors
        items = []
        for selector in ['.list-vb .item-vb', '.search-result .result-item', 
                        'div[class*="item"]', 'tr.titlecolor1', 'tr.titlecolor2']:
            items = soup.select(selector)
            if items:
                break
        
        # Fallback to table rows
        if not items:
            for table in soup.find_all('table'):
                rows = table.find_all('tr')
                if len(rows) > 1:
                    items = rows
                    break
        
        for item in items:
            try:
                doc = self._parse_document_item(item)
                if doc and doc.get('title'):
                    documents.append(doc)
            except Exception as e:
                self.logger.debug(f"Error parsing item: {e}")
        
        return documents

    def _parse_document_item(self, item) -> Optional[Dict]:
        """Parse a document item from search results"""
        doc = {}
        
        # Extract link and title
        link_tag = item.find('a')
        if link_tag:
            doc['title'] = link_tag.get_text(strip=True)
            href = link_tag.get('href', '')
            if href:
                doc['url'] = self._build_full_url(href)
                doc['doc_id'] = self._extract_doc_id(href)
        
        if not doc.get('title'):
            return None
        
        # Extract metadata from text
        text = item.get_text(separator='|', strip=True)
        parts = [p.strip() for p in text.split('|') if p.strip()]
        
        for part in parts:
            if 'số' in part.lower() and not doc.get('number'):
                doc['number'] = part.strip()
            if any(kw in part.lower() for kw in ['nghị định', 'quyết định', 'thông tư', 'luật']):
                if not doc.get('type'):
                    doc['type'] = part.strip()
            if any(kw in part.lower() for kw in ['chính phủ', 'quốc hội', 'bộ', 'ủy ban']):
                if not doc.get('issuer'):
                    doc['issuer'] = part.strip()
            date_match = re.search(r'\d{1,2}/\d{1,2}/\d{4}', part)
            if date_match and not doc.get('issue_date'):
                doc['issue_date'] = date_match.group()
        
        # Find PDF attachment
        doc['has_attachment'] = False
        for link in item.find_all('a'):
            href = link.get('href', '')
            text = link.get_text(strip=True).lower()
            if any(kw in text for kw in ['tệp đính kèm', 'download', 'tải về']) or href.endswith('.pdf'):
                doc['pdf_url'] = self._build_full_url(href)
                doc['has_attachment'] = True
                break
        
        doc['crawled_at'] = None
        return doc

    def _parse_document_detail(self, html: str) -> Optional[Dict]:
        """Parse document detail page"""
        soup = BeautifulSoup(html, 'html.parser')
        doc = {}
        
        try:
            # Title
            title_tag = soup.find('h1') or soup.find('h2', class_='title')
            if title_tag:
                doc['title'] = title_tag.get_text(strip=True)
            
            # Info table
            info_table = soup.find('table', class_='info') or soup.find('div', class_='thongtinvb')
            if info_table:
                for row in info_table.find_all('tr'):
                    cells = row.find_all(['td', 'th'])
                    if len(cells) >= 2:
                        label = cells[0].get_text(strip=True).lower()
                        value = cells[1].get_text(strip=True)
                        
                        if 'số' in label and 'hiệu' in label:
                            doc['number'] = value
                        elif 'loại' in label:
                            doc['type'] = value
                        elif 'cơ quan' in label or 'ban hành' in label:
                            doc['issuer'] = value
                        elif 'ngày' in label and 'ban hành' in label:
                            doc['issue_date'] = value
                        elif 'ngày' in label and 'hiệu lực' in label:
                            doc['effective_date'] = value
                        elif 'người' in label and 'ký' in label:
                            doc['signer'] = value
                        elif 'trích yếu' in label or 'nội dung' in label:
                            doc['summary'] = value
            
            # Find PDF attachment
            pdf_url = None
            for link in soup.find_all('a'):
                href = link.get('href', '')
                text = link.get_text(strip=True).lower()
                if any(kw in text for kw in ['tệp đính kèm', 'file đính kèm', 'tải về', 'download']) or href.endswith('.pdf'):
                    pdf_url = href
                    break
            
            if pdf_url:
                doc['pdf_url'] = self._build_full_url(pdf_url)
                doc['has_attachment'] = True
            else:
                doc['has_attachment'] = False
            
            # Full text content
            content_div = soup.find('div', class_='fulltext') or soup.find('div', class_='noidung')
            if content_div:
                doc['full_text_html'] = str(content_div)
                doc['full_text'] = content_div.get_text(separator='\n', strip=True)
                doc['has_html_fulltext'] = True
            else:
                doc['has_html_fulltext'] = False
            
            return doc
            
        except Exception as e:
            self.logger.error(f"Error parsing document detail: {e}")
            return None

    def _build_full_url(self, url: str) -> str:
        """Build full URL from relative URL"""
        if not url:
            return ''
        if url.startswith('http'):
            return url
        elif url.startswith('//'):
            return 'https:' + url
        elif url.startswith('/'):
            return self.base_url + url
        else:
            return self.base_url + '/' + url

    def _extract_doc_id(self, url: str) -> Optional[str]:
        """Extract document ID from URL"""
        for pattern in [r'/(\d+)/?$', r'id=(\d+)', r'docid=(\d+)']:
            match = re.search(pattern, url)
            if match:
                return match.group(1)
        return None

    def _save_results(self, documents: List[Dict], output_file: str):
        """Save results to JSON file"""
        output_path = Path(output_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        data = {
            'metadata': {
                'crawled_at': datetime.now().isoformat(),
                'total_documents': len(documents),
                'pages_crawled': self.stats['pages_crawled'],
                'source': self.search_url
            },
            'documents': documents
        }
        
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        
        self.logger.info(f"Saved {len(documents)} documents to {output_file}")
        print(f"\n✓ Saved: {output_file}")

    def _print_summary(self):
        """Print crawling summary"""
        print(f"\n{'='*80}\nCRAWLING SUMMARY\n{'='*80}")
        print(f"Pages crawled:     {self.stats['pages_crawled']}")
        print(f"Documents found:   {self.stats['documents_found']}")
        print(f"Errors:            {len(self.stats['errors'])}")
        if self.stats['errors']:
            print("\nErrors:")
            for error in self.stats['errors'][:5]:
                print(f"  - {error}")
        print(f"{'='*80}\n")
