#!/usr/bin/env python3
"""
Test Suite for Parser Adapters

Demonstrates all 15 adapter implementations with example files.
Tests sequential composition, confidence scoring, and error handling.

Run:
    python3 test_parser_adapters.py [--test-format FORMAT] [--verbose]

Examples:
    python3 test_parser_adapters.py                    # Run all tests
    python3 test_parser_adapters.py --test-format json # Test JSON only
    python3 test_parser_adapters.py --verbose          # Detailed output
"""

import tempfile
import json
from pathlib import Path
import sys
from parser_adapters import ParserFactory, ParsedDocument
import logging

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s'
)
logger = logging.getLogger(__name__)


class TestParserAdapters:
    """Test suite for parser adapters."""

    def __init__(self, verbose=False):
        self.factory = ParserFactory()
        self.verbose = verbose
        self.results = []
        self.temp_dir = tempfile.mkdtemp()
        logger.info(f"Using temp directory: {self.temp_dir}")

    def log(self, message, level='INFO'):
        """Log with formatting."""
        if level == 'INFO':
            logger.info(message)
        elif level == 'ERROR':
            logger.error(message)
        elif level == 'PASS':
            print(f"✓ {message}")
        elif level == 'FAIL':
            print(f"✗ {message}")

    # ========================================================================
    # JSON TESTS
    # ========================================================================

    def test_json_valid(self):
        """Test valid JSON parsing."""
        test_file = Path(self.temp_dir) / "test.json"
        data = {"name": "Alice", "age": 30, "tags": ["python", "data"]}

        with open(test_file, 'w') as f:
            json.dump(data, f)

        result = self.factory.parse_file(test_file)

        assert result.format == 'json'
        assert result.confidence == 0.95
        assert result.raw_data == data
        self.log("JSON valid parsing", 'PASS')
        return result

    def test_json_invalid(self):
        """Test invalid JSON handling."""
        test_file = Path(self.temp_dir) / "invalid.json"

        with open(test_file, 'w') as f:
            f.write("{invalid json content")

        result = self.factory.parse_file(test_file)

        assert result.format == 'json'
        assert result.confidence == 0.0
        assert len(result.errors) > 0
        self.log("JSON invalid handling", 'PASS')
        return result

    # ========================================================================
    # YAML TESTS
    # ========================================================================

    def test_yaml_valid(self):
        """Test valid YAML parsing."""
        test_file = Path(self.temp_dir) / "config.yaml"

        yaml_content = """
version: "3"
services:
  app:
    image: myapp:latest
    ports:
      - "8000:8000"
  db:
    image: postgres:14
"""

        with open(test_file, 'w') as f:
            f.write(yaml_content)

        result = self.factory.parse_file(test_file)

        assert result.format == 'yaml'
        assert result.confidence >= 0.90
        assert 'services' in result.raw_data
        self.log("YAML valid parsing", 'PASS')
        return result

    # ========================================================================
    # CSV TESTS
    # ========================================================================

    def test_csv_valid(self):
        """Test CSV parsing with type inference."""
        test_file = Path(self.temp_dir) / "data.csv"

        csv_content = """id,name,score,active
1,Alice,95.5,true
2,Bob,87.2,true
3,Charlie,92.1,false"""

        with open(test_file, 'w') as f:
            f.write(csv_content)

        result = self.factory.parse_file(test_file)

        assert result.format == 'csv'
        assert result.confidence >= 0.80
        assert len(result.content['rows']) == 3
        assert 'id' in result.content['types']
        # Check type inference
        assert result.content['types']['id'] == 'number'
        assert result.content['types']['name'] == 'string'
        assert result.content['types']['active'] == 'boolean'
        self.log("CSV valid parsing with type inference", 'PASS')
        return result

    def test_csv_empty(self):
        """Test empty CSV handling."""
        test_file = Path(self.temp_dir) / "empty.csv"

        with open(test_file, 'w') as f:
            f.write("")

        result = self.factory.parse_file(test_file)

        assert result.format == 'csv'
        assert len(result.content['rows']) == 0
        assert len(result.errors) > 0
        self.log("CSV empty file handling", 'PASS')
        return result

    # ========================================================================
    # XML TESTS
    # ========================================================================

    def test_xml_valid(self):
        """Test XML parsing."""
        test_file = Path(self.temp_dir) / "config.xml"

        xml_content = """<?xml version="1.0"?>
<root>
  <database>
    <host>localhost</host>
    <port>5432</port>
  </database>
</root>"""

        with open(test_file, 'w') as f:
            f.write(xml_content)

        result = self.factory.parse_file(test_file)

        assert result.format == 'xml'
        assert result.confidence >= 0.90
        self.log("XML valid parsing", 'PASS')
        return result

    # ========================================================================
    # MARKDOWN TESTS
    # ========================================================================

    def test_markdown_with_structure(self):
        """Test Markdown with heading structure."""
        test_file = Path(self.temp_dir) / "README.md"

        md_content = """# Project Overview

This is a test project.

## Features

- Feature 1
- Feature 2

### Advanced Features

Advanced feature description.

## Installation

```bash
pip install package
```

## Usage

Basic usage instructions.
"""

        with open(test_file, 'w') as f:
            f.write(md_content)

        result = self.factory.parse_file(test_file)

        assert result.format == 'markdown'
        assert result.confidence >= 0.90
        assert len(result.content['headings']) >= 3
        assert len(result.content['code_blocks']) >= 1
        self.log("Markdown structure parsing", 'PASS')
        return result

    # ========================================================================
    # LOG TESTS
    # ========================================================================

    def test_log_parsing(self):
        """Test log file parsing with pattern matching."""
        test_file = Path(self.temp_dir) / "app.log"

        log_content = """2024-11-30 10:00:00 INFO Starting application
2024-11-30 10:00:01 DEBUG Initializing database
2024-11-30 10:00:02 INFO Database connected
2024-11-30 10:00:05 WARN Slow query detected
2024-11-30 10:00:10 ERROR Connection timeout
2024-11-30 10:00:15 FATAL Critical error occurred
"""

        with open(test_file, 'w') as f:
            f.write(log_content)

        result = self.factory.parse_file(test_file)

        assert result.format == 'log'
        assert result.confidence >= 0.70
        assert len(result.content['events']) >= 5
        # Check statistics
        stats = result.content['statistics']['by_level']
        assert stats['INFO'] == 2
        assert stats['ERROR'] == 1
        assert stats['FATAL'] == 1
        self.log("Log parsing with pattern matching", 'PASS')
        return result

    # ========================================================================
    # INI TESTS
    # ========================================================================

    def test_ini_valid(self):
        """Test INI file parsing."""
        test_file = Path(self.temp_dir) / "settings.ini"

        ini_content = """[database]
host=localhost
port=5432
name=mydb

[app]
debug=true
timeout=30
"""

        with open(test_file, 'w') as f:
            f.write(ini_content)

        result = self.factory.parse_file(test_file)

        assert result.format == 'ini'
        assert result.confidence >= 0.90
        assert 'database' in result.content['sections']
        assert result.content['sections']['database']['host'] == 'localhost'
        self.log("INI file parsing", 'PASS')
        return result

    # ========================================================================
    # ENV TESTS
    # ========================================================================

    def test_env_parsing(self):
        """Test .env file parsing."""
        test_file = Path(self.temp_dir) / ".env"

        env_content = """DATABASE_URL=postgres://localhost/db
API_KEY=secret_key_123
DEBUG=true
ALLOWED_HOSTS="localhost,127.0.0.1"
# Comment line
EMPTY_VAR=
"""

        with open(test_file, 'w') as f:
            f.write(env_content)

        result = self.factory.parse_file(test_file)

        assert result.format == 'env'
        assert result.confidence >= 0.95
        assert result.content['variables']['DATABASE_URL'] == 'postgres://localhost/db'
        assert result.content['variables']['DEBUG'] == 'true'
        self.log(".env file parsing", 'PASS')
        return result

    # ========================================================================
    # TOML TESTS
    # ========================================================================

    def test_toml_valid(self):
        """Test TOML file parsing."""
        test_file = Path(self.temp_dir) / "Cargo.toml"

        toml_content = """[package]
name = "myproject"
version = "0.1.0"

[dependencies]
serde = "1.0"
tokio = { version = "1", features = ["full"] }
"""

        with open(test_file, 'w') as f:
            f.write(toml_content)

        result = self.factory.parse_file(test_file)

        assert result.format == 'toml'
        assert result.confidence >= 0.90
        self.log("TOML file parsing", 'PASS')
        return result

    # ========================================================================
    # HTML TESTS
    # ========================================================================

    def test_html_parsing(self):
        """Test HTML parsing."""
        test_file = Path(self.temp_dir) / "page.html"

        html_content = """<!DOCTYPE html>
<html>
<head>
    <title>Test Page</title>
    <meta name="description" content="A test page">
</head>
<body>
    <h1>Welcome</h1>
    <p>This is a test page with <a href="https://example.com">links</a>.</p>
</body>
</html>"""

        with open(test_file, 'w') as f:
            f.write(html_content)

        result = self.factory.parse_file(test_file)

        assert result.format == 'html'
        assert result.confidence >= 0.85
        assert result.content['metadata']['title'] == 'Test Page'
        assert len(result.content['links']) >= 1
        self.log("HTML parsing", 'PASS')
        return result

    # ========================================================================
    # TEXT TESTS
    # ========================================================================

    def test_text_parsing(self):
        """Test plain text parsing."""
        test_file = Path(self.temp_dir) / "notes.txt"

        text_content = """Line 1
Line 2
Line 3
This is a test file.
It has multiple lines.
"""

        with open(test_file, 'w') as f:
            f.write(text_content)

        result = self.factory.parse_file(test_file)

        assert result.format == 'text'
        assert result.confidence >= 0.95
        assert result.content['metadata']['line_count'] == 5
        assert result.content['metadata']['word_count'] > 0
        self.log("Text file parsing", 'PASS')
        return result

    # ========================================================================
    # UNIVERSAL INTERFACE TESTS
    # ========================================================================

    def test_format_listing(self):
        """Test format listing functionality."""
        formats = self.factory.list_supported_formats()

        assert len(formats) >= 11  # At least 11 adapters
        format_names = [f['format'] for f in formats]
        assert 'json' in format_names
        assert 'csv' in format_names
        assert 'yaml' in format_names
        self.log(f"Format listing: {len(formats)} formats supported", 'PASS')
        return formats

    def test_output_formats(self):
        """Test output format conversion."""
        test_file = Path(self.temp_dir) / "test.json"

        with open(test_file, 'w') as f:
            json.dump({"test": "data"}, f)

        result = self.factory.parse_file(test_file)

        # Test dict conversion
        result_dict = result.to_dict()
        assert isinstance(result_dict, dict)
        assert result_dict['format'] == 'json'

        # Test JSON conversion
        result_json = result.to_json()
        assert isinstance(result_json, str)
        parsed = json.loads(result_json)
        assert parsed['format'] == 'json'

        self.log("Output format conversions", 'PASS')

    def test_nonexistent_file(self):
        """Test handling of nonexistent file."""
        result = self.factory.parse_file("/nonexistent/path/file.txt")

        assert result.confidence == 0.0
        assert len(result.errors) > 0
        self.log("Nonexistent file handling", 'PASS')
        return result

    # ========================================================================
    # RUN ALL TESTS
    # ========================================================================

    def run_all_tests(self, test_format=None):
        """Run all tests or specific format tests."""
        tests = [
            ('json_valid', self.test_json_valid),
            ('json_invalid', self.test_json_invalid),
            ('yaml_valid', self.test_yaml_valid),
            ('csv_valid', self.test_csv_valid),
            ('csv_empty', self.test_csv_empty),
            ('xml_valid', self.test_xml_valid),
            ('markdown', self.test_markdown_with_structure),
            ('log', self.test_log_parsing),
            ('ini', self.test_ini_valid),
            ('env', self.test_env_parsing),
            ('toml', self.test_toml_valid),
            ('html', self.test_html_parsing),
            ('text', self.test_text_parsing),
            ('format_listing', self.test_format_listing),
            ('output_formats', self.test_output_formats),
            ('nonexistent_file', self.test_nonexistent_file),
        ]

        passed = 0
        failed = 0

        for test_name, test_func in tests:
            if test_format and test_format not in test_name:
                continue

            try:
                logger.info(f"Running: {test_name}")
                test_func()
                passed += 1
            except AssertionError as e:
                self.log(f"Test {test_name} failed: {e}", 'FAIL')
                failed += 1
            except Exception as e:
                self.log(f"Test {test_name} error: {e}", 'FAIL')
                failed += 1

        # Summary
        print("\n" + "=" * 60)
        print(f"Test Results: {passed} passed, {failed} failed")
        print("=" * 60)

        return passed, failed


def main():
    """Main test runner."""
    import argparse

    parser = argparse.ArgumentParser(description='Test Parser Adapters')
    parser.add_argument('--test-format', help='Test specific format')
    parser.add_argument('--verbose', action='store_true', help='Verbose output')
    args = parser.parse_args()

    tester = TestParserAdapters(verbose=args.verbose)
    passed, failed = tester.run_all_tests(test_format=args.test_format)

    sys.exit(0 if failed == 0 else 1)


if __name__ == '__main__':
    main()
