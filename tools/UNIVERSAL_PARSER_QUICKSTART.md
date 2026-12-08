# Universal Parser Quick Start

The Universal Parser is a drop-in replacement for format-specific parsers. It automatically detects and parses 15+ file formats.

**Time to setup:** 2 minutes
**Time to first parse:** 30 seconds

## Installation

No installation needed! The parser is self-contained with only Python 3.7+ required.

```bash
# Optional: Install support for all formats
pip install pyyaml toml
```

## First Parse (30 seconds)

### Step 1: Create a test file

```bash
# JSON test
echo '{"name": "test", "value": 42}' > test.json

# Or CSV test
echo -e "name,value\ntest,42" > test.csv

# Or plain text
echo "Hello, World!" > test.txt
```

### Step 2: Parse it

```bash
python3 universal_parser.py --input test.json --pretty
```

### Step 3: See the result

Output shows:
- Detected format (JSON)
- Confidence score (0.95)
- Extracted structure
- Validation results
- Execution metadata

## Common Tasks

### Parse a single file

```bash
python3 universal_parser.py --input data.json --output result.json
```

### Parse multiple files (batch)

```bash
python3 universal_parser.py --batch "*.csv" --output results/
```

### Detect format only

```bash
python3 universal_parser.py --detect-only mystery.txt
# Output: Detected format: txt
```

### Show schema for format

```bash
python3 universal_parser.py --format-info csv
```

### Parse with pretty output

```bash
python3 universal_parser.py --input config.yaml --pretty
```

### Verbose debugging

```bash
python3 universal_parser.py --input data.log --verbose
```

## Supported Formats

| Category | Formats |
|----------|---------|
| Documents | PDF, DOCX, TXT, MD, HTML |
| Data | JSON, YAML, CSV, XML, TOML |
| Code | JavaScript, Python, TypeScript |
| Other | LOG, INI, ENV |

## Python Usage

```python
from universal_parser import UniversalParser

parser = UniversalParser()

# Single file
result = parser.parse("data.json")
print(f"Format: {result.format}")
print(f"Confidence: {result.confidence}")
print(f"Structured data: {result.content['structured_data']}")

# Batch processing
results = parser.parse_batch(["file1.json", "file2.csv", "file3.yaml"])

# Format detection
format_type = parser.detect_format("unknown.xyz")

# Schema info
schema = parser.get_schema("json")
```

## Output Format

Every parse returns a standardized structure:

```json
{
  "format": "detected_format",
  "confidence": 0.95,
  "metadata": {
    "file_path": "...",
    "file_size": 1234,
    "parse_time_ms": 2.5
  },
  "content": {
    "structured_data": { /* format-specific */ },
    "text_content": "raw text",
    "entities": [ /* extracted items */ ]
  },
  "validation": {
    "schema_valid": true,
    "errors": [],
    "warnings": []
  }
}
```

## Confidence Scores

Confidence indicates how reliably the format was detected and parsed:

- **0.90-1.0:** Explicit, high-confidence extraction (e.g., JSON field)
- **0.80-0.89:** Standard extraction (e.g., CSV column detection)
- **0.70-0.79:** Inferred or pattern-based (e.g., log level detection)
- **0.50-0.69:** Fallback detection (content-based pattern matching)

Higher confidence = more reliable parsing.

## Real-World Examples

### Example 1: Parse Application Logs

```bash
python3 universal_parser.py --input app.log --pretty
```

Extracts:
- Timestamps
- Log levels (ERROR, WARN, INFO, DEBUG)
- Event count and distribution

### Example 2: Extract Data from CSV

```bash
python3 universal_parser.py --input users.csv --pretty | jq '.content.structured_data.rows'
```

### Example 3: Analyze Code Structure

```bash
python3 universal_parser.py --input main.py --pretty | jq '.content.structured_data.functions'
```

### Example 4: Batch Convert Multiple Formats

```bash
python3 universal_parser.py --batch "data/*.{json,csv,yaml}" --output parsed/ --pretty
```

### Example 5: Python Integration

```python
from universal_parser import UniversalParser
import json

parser = UniversalParser()

# Parse config files
configs = parser.parse_batch([
    "config/app.json",
    "config/db.yaml",
    "config/cache.toml"
])

# Display results
for result in configs:
    print(f"{result.format}: {result.confidence:.0%} confidence")
    print(json.dumps(result.content["structured_data"], indent=2))
```

## Performance

- JSON parsing: < 5ms
- CSV parsing: < 10ms
- Log parsing: < 50ms
- Batch processing: 200+ files/sec

Perfect for:
- Real-time parsing in APIs
- Batch data processing pipelines
- Multi-format data ingestion
- Log analysis at scale

## Troubleshooting

### Parser not detecting format

```bash
# Use verbose mode to see why
python3 universal_parser.py --input file.xyz --verbose

# Or force detection
python3 universal_parser.py --detect-only file.xyz
```

### CSV parsing shows wrong columns

Ensure CSV has headers in first row. Parser treats first row as column names.

### Missing optional formats

Install optional dependencies:

```bash
pip install pyyaml      # YAML support
pip install toml        # TOML support
pip install python-docx # DOCX support
pip install pdfplumber  # PDF support
```

### Performance issues on large files

For files > 100MB, consider:
1. Process in chunks (split before parsing)
2. Use batch mode with smaller files
3. Future: Enable streaming mode (coming soon)

## Next Steps

1. **Try basic parsing:** `python3 universal_parser.py --input test.json --pretty`
2. **Explore formats:** Try each of the 15 formats
3. **Use in scripts:** Integrate into Python code
4. **Batch processing:** Parse directories of files
5. **Advanced:** Integrate with SET 4 (embedding generation) or SET 6 (Node.js)

## API Reference

### UniversalParser

```python
class UniversalParser:
    def parse(file_path: str, **options) -> ParseResult
    def parse_batch(file_paths: List[str], **options) -> List[ParseResult]
    def detect_format(file_path: str) -> str
    def get_schema(format: str) -> Dict
```

### ParseResult

```python
@dataclass
class ParseResult:
    format: str              # Detected format
    confidence: float        # 0.0-1.0
    metadata: Dict           # File info, timing
    content: Dict            # Structured data, text, entities
    validation: Dict         # Validation results

    def to_dict() -> Dict    # Convert to JSON-serializable dict
```

## Support & Help

- **Full documentation:** See `UNIVERSAL_PARSER_DOCS.md`
- **Format details:** Check "Format-Specific Behaviors" section
- **Architecture:** See "Class Hierarchy" in documentation
- **PLAYBOOK-10 integration:** See "PLAYBOOK-10 Integration"

---

Ready to parse? Start with:

```bash
python3 universal_parser.py --input your_file.json --pretty
```

*Last Updated: November 30, 2025*
