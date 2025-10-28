"""Configuration management"""

import json
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()


class Config:
    """Manage configuration settings"""

    def __init__(self, config_file='config.json'):
        self.config = self._load(config_file)
        self._init_directories()

    def _load(self, config_file):
        """Load config from JSON"""
        if Path(config_file).exists():
            with open(config_file, encoding='utf-8') as f:
                cfg = json.load(f)
                # Expand any environment variables referenced in the config
                return self._expand_env_vars(cfg)

        # Default config (used when config.json is not provided)
        cfg = {
            'elasticsearch': {
                'url': os.getenv('ELASTIC_URL', 'http://localhost:9200'),
                'username': os.getenv('ELASTIC_USERNAME'),
                'password': os.getenv('ELASTIC_PASSWORD'),
                'index_name': os.getenv('ELASTIC_INDEX', 'vanban_phapluat'),
                'batch_size': 50,
                'timeout': 60
            },
            'scraping': {
                'base_url': 'https://vanban.chinhphu.vn',
                'delay': 1.0,
                'max_retries': 3,
                'timeout': 30
            },
            'ocr': {
                'dpi': 300,
                'lang': 'vie',
                'cache_enabled': True
            },
            'directories': {
                'scraped': 'data/02_scraped',
                'pdfs': 'data/03_pdfs',
                'ocr_cache': 'data/04_ocr_cache',
                'processed': 'data/05_processed',
                'logs': 'logs'
            }
        }

        # Expand env vars in defaults as well
        return self._expand_env_vars(cfg)

    def _expand_env_vars(self, obj):
        """Recursively expand environment variables in config values.

        Strings containing "$VAR" or "${VAR}" will be expanded using
        the current environment (dotenv has been loaded at import time).
        """
        if isinstance(obj, dict):
            return {k: self._expand_env_vars(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [self._expand_env_vars(v) for v in obj]
        if isinstance(obj, str):
            # os.path.expandvars handles $VAR and ${VAR}
            return os.path.expandvars(obj)
        return obj

    def _init_directories(self):
        """Create directories if they don't exist"""
        for path in self.config['directories'].values():
            Path(path).mkdir(parents=True, exist_ok=True)

    def get(self, *keys, default=None):
        """Get nested config value"""
        value = self.config
        for key in keys:
            if isinstance(value, dict) and key in value:
                value = value[key]
            else:
                return default
        return value

    def get_es_client(self):
        """Get Elasticsearch client"""
        from elasticsearch import Elasticsearch
        import urllib3
        
        es_config = self.config['elasticsearch']
        url = es_config['url']
        username = es_config.get('username')
        password = es_config.get('password')
        
        # Suppress SSL warnings
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        
        # Create client
        kwargs = {'request_timeout': es_config.get('timeout', 60)}
        if username and password:
            kwargs['basic_auth'] = (username, password)
        
        return Elasticsearch([url], **kwargs)

    def get_dir(self, dir_type):
        """Get directory path"""
        path = Path(self.config['directories'].get(dir_type, f'data/{dir_type}'))
        path.mkdir(parents=True, exist_ok=True)
        return path

    def validate(self) -> dict:
        """Validate runtime dependencies and connections.

        Returns a dict with keys:
          - ok: bool
          - errors: list[str]
          - warnings: list[str]
        """
        import shutil

        results = {'ok': True, 'errors': [], 'warnings': []}

        # Check Elasticsearch
        try:
            es = self.get_es_client()
            if not es.ping():
                results['errors'].append('Elasticsearch ping failed')
        except Exception as e:
            results['errors'].append(f'Elasticsearch error: {e}')

        # Check Tesseract
        tcmd = self.get('ocr', 'tesseract_cmd') or os.getenv('TESSERACT_CMD')
        if tcmd:
            if not Path(tcmd).exists():
                results['errors'].append(f'Tesseract binary not found at: {tcmd}')
        else:
            if shutil.which('tesseract') is None:
                results['errors'].append('Tesseract not found in PATH and `ocr.tesseract_cmd` not set')

        # Check Poppler (pdftoppm)
        poppler = self.get('ocr', 'poppler_path') or os.getenv('POPPLER_PATH')
        if poppler:
            p = Path(poppler)
            # If poppler points to a bin dir, check pdftoppm inside
            pdftoppm = p / 'pdftoppm'
            if not pdftoppm.exists():
                results['errors'].append(f'pdftoppm not found in POPPLER_PATH: {poppler}')
        else:
            if shutil.which('pdftoppm') is None:
                results['errors'].append('pdftoppm not found in PATH and `ocr.poppler_path` not set')

        if results['errors']:
            results['ok'] = False

        return results


# Singleton
_config = None

def get_config():
    """Get config singleton"""
    global _config
    if _config is None:
        _config = Config()
    return _config

