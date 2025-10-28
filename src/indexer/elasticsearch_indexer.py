#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Elasticsearch Indexer cho văn bản pháp luật
"""

import logging
from typing import List, Dict, Optional
from datetime import datetime

from tqdm import tqdm


class ElasticsearchIndexer:
    """Indexer để index documents vào Elasticsearch"""

    def __init__(self, config):
        """
        Khởi tạo indexer

        Args:
            config: Config instance
        """
        self.config = config
        self.logger = logging.getLogger(__name__)

        # Get ES client
        self.es = config.get_es_client()

        # Get ES config
        es_config = config.config.get('elasticsearch', {})
        self.index_name = es_config.get('index_name', 'vanban_phapluat_fulltext')
        self.batch_size = es_config.get('batch_size', 50)

        # Stats
        self.stats = {
            'indexed': 0,
            'updated': 0,
            'failed': 0
        }

    def create_index(self, delete_if_exists: bool = False):
        """
        Tạo index với mapping tối ưu

        Args:
            delete_if_exists: Xóa index cũ nếu tồn tại
        """
        print(f"\n{'='*80}")
        print("CREATING ELASTICSEARCH INDEX")
        print(f"{'='*80}")
        print(f"Index name: {self.index_name}")

        # Check if exists
        if self.es.indices.exists(index=self.index_name):
            if delete_if_exists:
                print(f"Deleting existing index...")
                self.es.indices.delete(index=self.index_name)
                print("✓ Deleted")
            else:
                print("Index already exists")
                return

        # Create mapping
        mapping = self._get_mapping()

        # Create index
        self.es.indices.create(
            index=self.index_name,
            body={
                'settings': self._get_settings(),
                'mappings': mapping
            }
        )

        print("✓ Index created successfully")
        print(f"{'='*80}\n")

    def index_documents(self, documents: List[Dict]) -> int:
        """
        Index documents vào Elasticsearch

        Args:
            documents: List documents cần index

        Returns:
            Số lượng documents đã index
        """
        print(f"\n{'='*80}")
        print("INDEXING TO ELASTICSEARCH")
        print(f"{'='*80}")
        print(f"Index: {self.index_name}")
        print(f"Documents: {len(documents)}")
        print(f"Batch size: {self.batch_size}")
        print()

        # Ensure index exists
        if not self.es.indices.exists(index=self.index_name):
            print("Index does not exist. Creating...")
            self.create_index()

        # Index documents in batches
        total = len(documents)
        for i in tqdm(range(0, total, self.batch_size), desc="Indexing"):
            batch = documents[i:i + self.batch_size]
            self._index_batch(batch)

        # Print summary
        self._print_summary()

        return self.stats['indexed']

    def _index_batch(self, documents: List[Dict]):
        """
        Index một batch documents

        Args:
            documents: Batch documents
        """
        from elasticsearch import helpers

        actions = []
        for doc in documents:
            try:
                # Prepare document for indexing
                doc_body = self._prepare_document(doc)

                # Create action
                action = {
                    '_index': self.index_name,
                    '_id': doc.get('doc_id') or doc.get('url'),  # Dùng doc_id hoặc URL làm _id
                    '_source': doc_body
                }

                actions.append(action)

            except Exception as e:
                self.logger.error(f"Error preparing document: {e}")
                self.stats['failed'] += 1

        # Bulk index
        if actions:
            try:
                success, failed = helpers.bulk(
                    self.es,
                    actions,
                    raise_on_error=False,
                    raise_on_exception=False
                )

                self.stats['indexed'] += success
                self.stats['failed'] += len(failed) if isinstance(failed, list) else 0

            except Exception as e:
                self.logger.error(f"Bulk indexing error: {e}")
                self.stats['failed'] += len(actions)

    def _prepare_document(self, doc: Dict) -> Dict:
        """
        Chuẩn bị document để index

        Args:
            doc: Raw document

        Returns:
            Document đã chuẩn bị
        """
        # Fields cơ bản
        prepared = {
            'title': doc.get('title', ''),
            'number': doc.get('number', ''),
            'type': doc.get('type', ''),
            'issuer': doc.get('issuer', ''),
            'issue_date': doc.get('issue_date', ''),
            'effective_date': doc.get('effective_date', ''),
            'signer': doc.get('signer', ''),
            'summary': doc.get('summary', ''),
            'url': doc.get('url', ''),
            'pdf_url': doc.get('pdf_url', ''),
            'doc_id': doc.get('doc_id', ''),
        }

        # Full text (quan trọng nhất cho search)
        if doc.get('full_text'):
            prepared['full_text'] = doc['full_text']

        # Metadata
        prepared['indexed_at'] = datetime.now().isoformat()
        prepared['ocr_processed'] = doc.get('ocr_processed', False)

        # Remove empty fields
        prepared = {k: v for k, v in prepared.items() if v}

        return prepared

    def _get_settings(self) -> Dict:
        """
        Get index settings

        Returns:
            Settings dict
        """
        return {
            'number_of_shards': 1,
            'number_of_replicas': 1,
            'analysis': {
                'analyzer': {
                    'vietnamese': {
                        'type': 'standard',
                        'stopwords': '_vietnamese_'
                    }
                }
            }
        }

    def _get_mapping(self) -> Dict:
        """
        Get index mapping tối ưu cho văn bản pháp luật

        Returns:
            Mapping dict
        """
        return {
            'properties': {
                'title': {
                    'type': 'text',
                    'analyzer': 'vietnamese',
                    'fields': {
                        'keyword': {'type': 'keyword'}
                    }
                },
                'number': {
                    'type': 'keyword'
                },
                'type': {
                    'type': 'keyword'
                },
                'issuer': {
                    'type': 'text',
                    'analyzer': 'vietnamese',
                    'fields': {
                        'keyword': {'type': 'keyword'}
                    }
                },
                'issue_date': {
                    'type': 'keyword'
                },
                'effective_date': {
                    'type': 'keyword'
                },
                'signer': {
                    'type': 'text',
                    'analyzer': 'vietnamese'
                },
                'summary': {
                    'type': 'text',
                    'analyzer': 'vietnamese'
                },
                'full_text': {
                    'type': 'text',
                    'analyzer': 'vietnamese'
                },
                'url': {
                    'type': 'keyword'
                },
                'pdf_url': {
                    'type': 'keyword'
                },
                'doc_id': {
                    'type': 'keyword'
                },
                'indexed_at': {
                    'type': 'date'
                },
                'ocr_processed': {
                    'type': 'boolean'
                }
            }
        }

    def search(self, query: str, size: int = 10) -> List[Dict]:
        """
        Tìm kiếm văn bản

        Args:
            query: Query string
            size: Số lượng kết quả

        Returns:
            List kết quả
        """
        try:
            response = self.es.search(
                index=self.index_name,
                body={
                    'query': {
                        'multi_match': {
                            'query': query,
                            'fields': ['title^3', 'full_text', 'summary^2', 'number^2'],
                            'type': 'best_fields',
                            'operator': 'or'
                        }
                    },
                    'highlight': {
                        'fields': {
                            'full_text': {},
                            'title': {},
                            'summary': {}
                        },
                        'pre_tags': ['<mark>'],
                        'post_tags': ['</mark>']
                    },
                    'size': size
                }
            )

            results = []
            for hit in response['hits']['hits']:
                result = {
                    'score': hit['_score'],
                    'doc': hit['_source'],
                    'highlights': hit.get('highlight', {})
                }
                results.append(result)

            return results

        except Exception as e:
            self.logger.error(f"Search error: {e}")
            return []

    def get_stats(self) -> Dict:
        """
        Lấy thống kê index

        Returns:
            Stats dict
        """
        try:
            if not self.es.indices.exists(index=self.index_name):
                return {'exists': False}

            stats = self.es.indices.stats(index=self.index_name)
            count = self.es.count(index=self.index_name)

            return {
                'exists': True,
                'doc_count': count['count'],
                'size_in_bytes': stats['_all']['total']['store']['size_in_bytes'],
                'size_mb': stats['_all']['total']['store']['size_in_bytes'] / 1024 / 1024
            }

        except Exception as e:
            self.logger.error(f"Error getting stats: {e}")
            return {'error': str(e)}

    def _print_summary(self):
        """In tổng kết indexing"""
        print(f"\n{'='*80}")
        print("INDEXING SUMMARY")
        print(f"{'='*80}")
        print(f"Indexed:           {self.stats['indexed']}")
        print(f"Updated:           {self.stats['updated']}")
        print(f"Failed:            {self.stats['failed']}")

        # Get current stats
        current_stats = self.get_stats()
        if current_stats.get('exists'):
            print(f"Total in index:    {current_stats['doc_count']}")
            print(f"Index size:        {current_stats['size_mb']:.2f} MB")

        print(f"{'='*80}\n")
