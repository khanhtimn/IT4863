#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PDF Downloader với retry logic và progress tracking
"""

import time
import logging
from typing import List, Dict, Optional
from pathlib import Path
import hashlib

import requests
from tqdm import tqdm


class PDFDownloader:
    """Downloader để tải PDF files"""

    def __init__(self, config, output_dir: Optional[str] = None):
        """
        Khởi tạo downloader

        Args:
            config: Config instance
            output_dir: Thư mục output (mặc định từ config)
        """
        self.config = config
        self.logger = logging.getLogger(__name__)

        # Output directory
        if output_dir:
            self.output_dir = Path(output_dir)
        else:
            self.output_dir = config.get_dir('pdfs')

        self.output_dir.mkdir(parents=True, exist_ok=True)

        # Lấy config
        scraping_config = config.config.get('scraping', {})
        self.max_retries = scraping_config.get('max_retries', 3)
        self.timeout = scraping_config.get('timeout', 30)
        self.delay = scraping_config.get('delay', 1.0)

        # Setup session
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept': 'application/pdf,*/*'
        })

        # Stats
        self.stats = {
            'downloaded': 0,
            'skipped': 0,
            'failed': 0,
            'total_bytes': 0
        }

    def download_from_documents(self, documents: List[Dict], max_downloads: Optional[int] = None) -> List[Dict]:
        """
        Download PDFs từ danh sách documents

        Args:
            documents: List documents có pdf_url
            max_downloads: Số lượng tối đa cần download (None = all)

        Returns:
            List documents đã download thành công với pdf_path
        """
        print(f"\n{'='*80}")
        print("DOWNLOADING PDFs")
        print(f"{'='*80}")

        # Lọc documents có pdf_url
        docs_with_pdf = [doc for doc in documents if doc.get('pdf_url')]
        total = len(docs_with_pdf)

        if max_downloads:
            docs_with_pdf = docs_with_pdf[:max_downloads]
            total = len(docs_with_pdf)

        print(f"Total documents with PDF: {total}")
        print(f"Output directory: {self.output_dir}")
        print()

        downloaded_docs = []

        # Download từng file
        for doc in tqdm(docs_with_pdf, desc="Downloading PDFs"):
            try:
                pdf_url = doc['pdf_url']
                filename = self._generate_filename(doc)
                filepath = self.output_dir / filename

                # Skip nếu đã tồn tại
                if filepath.exists():
                    self.logger.debug(f"Skipped (exists): {filename}")
                    self.stats['skipped'] += 1
                    doc['pdf_path'] = str(filepath)
                    downloaded_docs.append(doc)
                    continue

                # Download
                success = self._download_file(pdf_url, filepath)

                if success:
                    doc['pdf_path'] = str(filepath)
                    downloaded_docs.append(doc)
                    self.stats['downloaded'] += 1
                else:
                    self.stats['failed'] += 1

                # Delay giữa các downloads
                time.sleep(self.delay)

            except Exception as e:
                self.logger.error(f"Error downloading {doc.get('pdf_url')}: {e}")
                self.stats['failed'] += 1

        # Print summary
        self._print_summary()

        return downloaded_docs

    def download_file(self, url: str, output_path: Optional[str] = None) -> Optional[str]:
        """
        Download một file PDF

        Args:
            url: URL của PDF
            output_path: Path lưu file (mặc định auto-generate)

        Returns:
            Path của file đã download hoặc None nếu thất bại
        """
        if not output_path:
            filename = self._generate_filename_from_url(url)
            filepath = self.output_dir / filename
        else:
            filepath = Path(output_path)

        success = self._download_file(url, filepath)

        return str(filepath) if success else None

    def _download_file(self, url: str, filepath: Path) -> bool:
        """
        Download file với retry logic

        Args:
            url: URL của file
            filepath: Path lưu file

        Returns:
            True nếu thành công
        """
        for attempt in range(self.max_retries):
            try:
                response = self.session.get(url, timeout=self.timeout, stream=True)
                response.raise_for_status()

                # Check content type
                content_type = response.headers.get('Content-Type', '')
                if 'application/pdf' not in content_type and 'octet-stream' not in content_type:
                    self.logger.warning(f"Unexpected content type: {content_type} for {url}")

                # Write file
                filepath.parent.mkdir(parents=True, exist_ok=True)

                with open(filepath, 'wb') as f:
                    for chunk in response.iter_content(chunk_size=8192):
                        if chunk:
                            f.write(chunk)
                            self.stats['total_bytes'] += len(chunk)

                # Verify file
                if filepath.stat().st_size > 0:
                    self.logger.debug(f"Downloaded: {filepath.name} ({filepath.stat().st_size} bytes)")
                    return True
                else:
                    self.logger.warning(f"Downloaded file is empty: {filepath}")
                    filepath.unlink(missing_ok=True)
                    return False

            except requests.exceptions.RequestException as e:
                self.logger.warning(f"Attempt {attempt + 1} failed for {url}: {e}")

                if attempt == self.max_retries - 1:
                    return False

                time.sleep(self.delay * (attempt + 1))

        return False

    def _generate_filename(self, doc: Dict) -> str:
        """
        Generate filename từ document info

        Args:
            doc: Document dict

        Returns:
            Filename
        """
        # Thử dùng doc_id hoặc số hiệu
        if doc.get('doc_id'):
            base = f"doc_{doc['doc_id']}"
        elif doc.get('number'):
            # Làm sạch số hiệu để làm filename
            number = doc['number'].replace('/', '_').replace('\\', '_')
            number = ''.join(c if c.isalnum() or c in '-_' else '_' for c in number)
            base = f"doc_{number}"
        else:
            # Dùng hash của URL
            url_hash = hashlib.md5(doc.get('pdf_url', '').encode()).hexdigest()[:8]
            base = f"doc_{url_hash}"

        return f"{base}.pdf"

    def _generate_filename_from_url(self, url: str) -> str:
        """
        Generate filename từ URL

        Args:
            url: PDF URL

        Returns:
            Filename
        """
        # Thử extract filename từ URL
        if '/' in url:
            filename = url.split('/')[-1]
            if filename.endswith('.pdf'):
                return filename

        # Fallback: dùng hash
        url_hash = hashlib.md5(url.encode()).hexdigest()[:8]
        return f"doc_{url_hash}.pdf"

    def _print_summary(self):
        """In tổng kết download"""
        print(f"\n{'='*80}")
        print("DOWNLOAD SUMMARY")
        print(f"{'='*80}")
        print(f"Downloaded:        {self.stats['downloaded']}")
        print(f"Skipped (exists):  {self.stats['skipped']}")
        print(f"Failed:            {self.stats['failed']}")
        print(f"Total size:        {self.stats['total_bytes'] / 1024 / 1024:.2f} MB")
        print(f"{'='*80}\n")
