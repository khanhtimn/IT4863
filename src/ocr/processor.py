#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
OCR Processor với Tesseract và caching
"""

import os
import json
import logging
import hashlib
from typing import List, Dict, Optional
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

import pytesseract
from pdf2image import convert_from_path
from PIL import Image
from tqdm import tqdm


class OCRProcessor:
    """Processor để OCR PDF files"""

    def __init__(self, config):
        """
        Khởi tạo OCR processor

        Args:
            config: Config instance
        """
        self.config = config
        self.logger = logging.getLogger(__name__)

        # Lấy OCR config
        ocr_config = config.config.get('ocr', {})
        self.dpi = ocr_config.get('dpi', 200)  # Reduced from 300 for speed
        self.tesseract_config = ocr_config.get('tesseract_config', '--oem 3 --psm 3 -l vie')  # PSM 3 faster
        self.cache_enabled = ocr_config.get('cache_enabled', True)
        self.max_workers = ocr_config.get('max_workers', 4)  # Parallel processing

        # Tesseract command
        if ocr_config.get('tesseract_cmd'):
            pytesseract.pytesseract.tesseract_cmd = ocr_config['tesseract_cmd']

        # Poppler path (cho pdf2image)
        self.poppler_path = ocr_config.get('poppler_path')

        # Cache directory
        self.cache_dir = config.get_dir('ocr_cache')

        # Stats
        self.stats = {
            'processed': 0,
            'cached': 0,
            'failed': 0,
            'total_pages': 0
        }

    def process_documents(self, documents: List[Dict], max_docs: Optional[int] = None) -> List[Dict]:
        """
        OCR nhiều documents

        Args:
            documents: List documents có pdf_path
            max_docs: Số lượng tối đa cần xử lý

        Returns:
            List documents đã OCR với full_text
        """
        print(f"\n{'='*80}")
        print("OCR PROCESSING")
        print(f"{'='*80}")

        # Lọc documents có pdf_path
        docs_with_pdf = [doc for doc in documents if doc.get('pdf_path')]

        if max_docs:
            docs_with_pdf = docs_with_pdf[:max_docs]

        total = len(docs_with_pdf)
        print(f"Total documents to process: {total}")
        print(f"DPI: {self.dpi}")
        print(f"Tesseract config: {self.tesseract_config}")
        print(f"Cache: {'Enabled' if self.cache_enabled else 'Disabled'}")
        print()

        processed_docs = []

        # Xử lý từng document
        for doc in tqdm(docs_with_pdf, desc="OCR Processing"):
            try:
                full_text = self.process_pdf(doc['pdf_path'])

                if full_text:
                    doc['full_text'] = full_text
                    doc['ocr_processed'] = True
                    processed_docs.append(doc)
                    self.stats['processed'] += 1
                else:
                    doc['ocr_processed'] = False
                    self.stats['failed'] += 1

            except Exception as e:
                self.logger.error(f"Error processing {doc.get('pdf_path')}: {e}")
                doc['ocr_processed'] = False
                doc['ocr_error'] = str(e)
                self.stats['failed'] += 1

        # Print summary
        self._print_summary()

        return processed_docs

    def process_pdf(self, pdf_path: str) -> Optional[str]:
        """
        OCR một file PDF

        Args:
            pdf_path: Path đến PDF file

        Returns:
            Text đã OCR hoặc None
        """
        pdf_file = Path(pdf_path)

        if not pdf_file.exists():
            self.logger.error(f"PDF not found: {pdf_path}")
            return None

        # Check cache
        if self.cache_enabled:
            cached_text = self._get_from_cache(pdf_file)
            if cached_text is not None:
                self.logger.debug(f"Using cached OCR: {pdf_file.name}")
                self.stats['cached'] += 1
                return cached_text

        try:
            # Convert PDF to images
            self.logger.debug(f"Converting PDF to images: {pdf_file.name}")

            convert_kwargs = {
                'dpi': self.dpi,
                'fmt': 'ppm',  # Faster than JPEG
                'thread_count': 2  # Parallel PDF conversion
            }

            if self.poppler_path:
                convert_kwargs['poppler_path'] = self.poppler_path

            images = convert_from_path(pdf_path, **convert_kwargs)
            self.stats['total_pages'] += len(images)

            self.logger.debug(f"OCR {len(images)} pages: {pdf_file.name}")

            # OCR pages in parallel
            text_pages = [''] * len(images)
            
            def ocr_page(idx_img):
                idx, image = idx_img
                try:
                    return idx, pytesseract.image_to_string(image, config=self.tesseract_config)
                except Exception as e:
                    self.logger.warning(f"Error OCR page {idx+1} of {pdf_file.name}: {e}")
                    return idx, ""
            
            with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
                futures = {executor.submit(ocr_page, (i, img)): i for i, img in enumerate(images)}
                for future in as_completed(futures):
                    idx, text = future.result()
                    text_pages[idx] = text

            # Combine text
            full_text = '\n\n=== TRANG MỚI ===\n\n'.join(text_pages)

            # Clean text
            full_text = self._clean_text(full_text)

            # Save to cache
            if self.cache_enabled and full_text:
                self._save_to_cache(pdf_file, full_text)

            return full_text

        except Exception as e:
            self.logger.error(f"Error processing PDF {pdf_path}: {e}")
            return None

    def _clean_text(self, text: str) -> str:
        """
        Làm sạch text sau OCR

        Args:
            text: Raw OCR text

        Returns:
            Cleaned text
        """
        if not text:
            return ""

        # Remove excessive whitespace
        lines = text.split('\n')
        cleaned_lines = []

        for line in lines:
            line = line.strip()
            if line:
                cleaned_lines.append(line)

        text = '\n'.join(cleaned_lines)

        # Remove excessive newlines
        while '\n\n\n' in text:
            text = text.replace('\n\n\n', '\n\n')

        return text.strip()

    def _get_from_cache(self, pdf_file: Path) -> Optional[str]:
        """
        Lấy OCR result từ cache

        Args:
            pdf_file: PDF file path

        Returns:
            Cached text hoặc None
        """
        cache_file = self._get_cache_file(pdf_file)

        if cache_file.exists():
            try:
                with open(cache_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    return data.get('text', '')
            except Exception as e:
                self.logger.warning(f"Error reading cache {cache_file}: {e}")

        return None

    def _save_to_cache(self, pdf_file: Path, text: str):
        """
        Lưu OCR result vào cache

        Args:
            pdf_file: PDF file path
            text: OCR text
        """
        cache_file = self._get_cache_file(pdf_file)

        try:
            cache_file.parent.mkdir(parents=True, exist_ok=True)

            data = {
                'pdf_file': str(pdf_file),
                'pdf_hash': self._get_file_hash(pdf_file),
                'text': text
            }

            with open(cache_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)

        except Exception as e:
            self.logger.warning(f"Error saving cache {cache_file}: {e}")

    def _get_cache_file(self, pdf_file: Path) -> Path:
        """
        Get cache file path

        Args:
            pdf_file: PDF file path

        Returns:
            Cache file path
        """
        pdf_hash = self._get_file_hash(pdf_file)
        cache_filename = f"{pdf_file.stem}_{pdf_hash}.json"
        return self.cache_dir / cache_filename

    def _get_file_hash(self, filepath: Path) -> str:
        """
        Calculate file hash

        Args:
            filepath: File path

        Returns:
            Hash string
        """
        hash_md5 = hashlib.md5()

        with open(filepath, 'rb') as f:
            for chunk in iter(lambda: f.read(4096), b""):
                hash_md5.update(chunk)

        return hash_md5.hexdigest()[:8]

    def _print_summary(self):
        """In tổng kết OCR"""
        print(f"\n{'='*80}")
        print("OCR SUMMARY")
        print(f"{'='*80}")
        print(f"Processed:         {self.stats['processed']}")
        print(f"From cache:        {self.stats['cached']}")
        print(f"Failed:            {self.stats['failed']}")
        print(f"Total pages:       {self.stats['total_pages']}")
        print(f"{'='*80}\n")
