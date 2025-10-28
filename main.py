#!/usr/bin/env python3
"""Vietnamese legal document scraper with OCR and Elasticsearch indexing"""

import sys
import json
import logging
import time
import argparse
from pathlib import Path
from datetime import datetime

from tqdm import tqdm

sys.path.insert(0, str(Path(__file__).parent / 'src'))

from src.config import get_config
from src.crawler import LegalDocumentCrawler
from src.utils import PDFDownloader
from src.ocr import OCRProcessor
from src.indexer import ElasticsearchIndexer


def setup_logging(config):
    """Setup logging"""
    log_dir = config.get_dir('logs')
    log_file = log_dir / f'scraper_{datetime.now():%Y%m%d_%H%M%S}.log'
    
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler(log_file, encoding='utf-8'),
            logging.StreamHandler()
        ]
    )
    return logging.getLogger(__name__)


def run_pipeline(max_pages=2, max_pdfs=5, fetch_details=True):
    """Run full scraping pipeline"""
    start_time = datetime.now()
    
    print(f"\n{'='*80}")
    print("VIETNAMESE LEGAL DOCUMENT SCRAPER")
    print(f"{'='*80}")
    print(f"Started: {start_time:%Y-%m-%d %H:%M:%S}")
    print(f"Config: {max_pages} pages, {max_pdfs} PDFs, fetch_details={fetch_details}\n")
    
    # Initialize
    config = get_config()
    logger = setup_logging(config)
    
    crawler = LegalDocumentCrawler(config)
    downloader = PDFDownloader(config)
    ocr_processor = OCRProcessor(config)
    indexer = ElasticsearchIndexer(config)
    
    stats = {'crawled': 0, 'downloaded': 0, 'ocr_processed': 0, 'indexed': 0}
    
    # Test Elasticsearch
    print("Testing Elasticsearch connection...")
    try:
        es_client = config.get_es_client()
        if not es_client.ping():
            raise Exception("Cannot ping Elasticsearch")
        print("✓ Elasticsearch connected\n")
    except Exception as e:
        print(f"✗ Elasticsearch connection failed: {e}")
        print("Please check your .env file and connection settings")
        return False
    
    print(f"{'-'*80}\n")
    
    # Step 1: Crawl
    print("STEP 1: CRAWLING SEARCH RESULTS")
    print(f"{'-'*80}")
    scraped_file = config.get_dir('scraped') / f'scraped_{datetime.now():%Y%m%d_%H%M%S}.json'
    documents = crawler.crawl(max_pages=max_pages, output_file=str(scraped_file))
    
    if not documents:
        print("✗ No documents crawled!")
        return False
    
    stats['crawled'] = len(documents)
    print(f"✓ Found {len(documents)} documents\n")
    
    # Step 1.5: Fetch details
    if fetch_details:
        print("STEP 1.5: FETCHING DETAIL PAGES")
        print(f"{'-'*80}")
        delay = config.get('scraping', 'delay', default=1.0)
        
        for doc in tqdm(documents[:max_pdfs], desc="Fetching details"):
            if doc.get('url'):
                try:
                    detail_info = crawler.get_document_detail(doc['url'])
                    if detail_info:
                        for key, value in detail_info.items():
                            if value and (not doc.get(key) or key in ['pdf_url', 'has_attachment']):
                                doc[key] = value
                    time.sleep(delay)
                except Exception as e:
                    logger.error(f"Error fetching detail for {doc.get('url')}: {e}")
        
        docs_with_pdf = len([d for d in documents if d.get('pdf_url')])
        print(f"✓ Found {docs_with_pdf} documents with PDF attachments\n")
    
    # Step 2: Download PDFs
    print("STEP 2: DOWNLOADING PDF ATTACHMENTS")
    print(f"{'-'*80}")
    documents = downloader.download_from_documents(documents, max_downloads=max_pdfs)
    stats['downloaded'] = len([d for d in documents if d.get('pdf_path')])
    print(f"✓ Downloaded {stats['downloaded']} PDF files\n")
    
    # Step 3: OCR
    print("STEP 3: OCR PROCESSING (Vietnamese)")
    print(f"{'-'*80}")
    documents = ocr_processor.process_documents(documents, max_docs=max_pdfs)
    stats['ocr_processed'] = len([d for d in documents if d.get('full_text')])
    print(f"✓ OCR processed {stats['ocr_processed']} documents\n")
    
    # Show sample
    sample_doc = next((d for d in documents if d.get('full_text')), None)
    if sample_doc:
        print("Sample extracted text (first 200 chars):")
        print(f"{'-'*80}")
        print(sample_doc['full_text'][:200] + "...")
        print(f"{'-'*80}\n")
    
    # Save processed data
    processed_file = config.get_dir('processed') / f'processed_{datetime.now():%Y%m%d_%H%M%S}.json'
    data = {
        'metadata': {
            'processed_at': datetime.now().isoformat(),
            'total_documents': len(documents),
            'documents_with_fulltext': len([d for d in documents if d.get('full_text')]),
            'documents_with_pdf': len([d for d in documents if d.get('pdf_url')])
        },
        'documents': documents
    }
    
    with open(processed_file, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    
    print(f"✓ Saved processed data: {processed_file}\n")
    
    # Step 4: Index to Elasticsearch
    print("STEP 4: INDEXING TO ELASTICSEARCH")
    print(f"{'-'*80}")
    
    if not indexer.es.indices.exists(index=indexer.index_name):
        print("Creating index...")
        indexer.create_index()
    
    stats['indexed'] = indexer.index_documents(documents)
    
    # Summary
    elapsed = (datetime.now() - start_time).total_seconds()
    print(f"\n{'='*80}")
    print("PIPELINE COMPLETED!")
    print(f"{'='*80}")
    print(f"Time elapsed:      {elapsed:.1f}s ({elapsed/60:.1f} minutes)")
    print(f"Crawled:           {stats['crawled']}")
    print(f"Downloaded PDFs:   {stats['downloaded']}")
    print(f"OCR processed:     {stats['ocr_processed']}")
    print(f"Indexed:           {stats['indexed']}")
    print(f"\nElasticsearch URL: {config.get('elasticsearch', 'url')}")
    print(f"Index name:        {indexer.index_name}")
    print(f"{'='*80}\n")
    
    return True


def search_documents(query, size=10):
    """Search indexed documents"""
    config = get_config()
    indexer = ElasticsearchIndexer(config)
    
    print(f"\n{'='*80}")
    print(f"SEARCHING: {query}")
    print(f"{'='*80}\n")
    
    results = indexer.search(query, size=size)
    
    if not results:
        print("No results found!\n")
        return []
    
    print(f"Found {len(results)} results:")
    print(f"{'-'*80}\n")
    
    for i, result in enumerate(results, 1):
        doc = result['doc']
        score = result['score']
        
        print(f"{i}. [{score:.2f}] {doc.get('title', 'N/A')}")
        print(f"   Số hiệu: {doc.get('number', 'N/A')}")
        print(f"   Loại: {doc.get('type', 'N/A')}")
        print(f"   Cơ quan: {doc.get('issuer', 'N/A')}")
        
        if result.get('highlights'):
            print("   Highlights:")
            for field, snippets in result['highlights'].items():
                for snippet in snippets[:2]:
                    print(f"     {field}: {snippet[:200]}...")
        print()
    
    return results


def main():
    """Entry point"""
    parser = argparse.ArgumentParser(
        description='Vietnamese legal document scraper with OCR and Elasticsearch indexing',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Run full pipeline with defaults (2 pages, 5 PDFs)
  python main.py

  # Scrape 5 pages and process 10 PDFs
  python main.py --pages 5 --pdfs 10

  # Fetch and index EVERYTHING available
  python main.py --all

  # Skip fetching detail pages (faster but may miss PDF URLs)
  python main.py --no-details

  # Search indexed documents
  python main.py --search "chuyển đổi số"

  # Create/reset Elasticsearch index
  python main.py --create-index
        """
    )
    
    parser.add_argument('--all', action='store_true', help='Fetch and index ALL available documents (may take hours)')
    parser.add_argument('--pages', type=int, default=2, help='Number of search pages to crawl (default: 2)')
    parser.add_argument('--pdfs', type=int, default=5, help='Number of PDFs to download and OCR (default: 5)')
    parser.add_argument('--no-details', action='store_true', help='Skip fetching detail pages (faster)')
    parser.add_argument('--search', type=str, help='Search indexed documents')
    parser.add_argument('--search-size', type=int, default=10, help='Number of search results (default: 10)')
    parser.add_argument('--create-index', action='store_true', help='Create/reset Elasticsearch index')
    
    args = parser.parse_args()
    
    # Create index
    if args.create_index:
        config = get_config()
        indexer = ElasticsearchIndexer(config)
        print("Creating/resetting Elasticsearch index...")
        indexer.create_index(delete_if_exists=True)
        print("✓ Index created\n")
        return
    
    # Search
    if args.search:
        search_documents(args.search, size=args.search_size)
        return
    
    # Fetch everything
    if args.all:
        print("\n" + "="*80)
        print("FETCH ALL MODE - This will process ALL available documents")
        print("="*80)
        print("⚠️  Warning: This may take several hours to complete!")
        print("Estimated time: 6-12 hours depending on total documents")
        print()
        
        confirm = input("Continue? (yes/no): ").strip().lower()
        if confirm not in ['yes', 'y']:
            print("Cancelled.")
            return
        
        # Use large numbers to fetch everything
        # Most sites have pagination limits, so we use a very high number
        run_pipeline(
            max_pages=9999,  # Process all available pages
            max_pdfs=999999,  # Process all found PDFs
            fetch_details=not args.no_details
        )
        return
    
    # Run pipeline with specified limits
    run_pipeline(
        max_pages=args.pages,
        max_pdfs=args.pdfs,
        fetch_details=not args.no_details
    )


if __name__ == '__main__':
    main()
